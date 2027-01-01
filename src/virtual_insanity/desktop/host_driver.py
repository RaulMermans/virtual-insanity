"""Contract for controlling the operator's own desktop.

Separate from the isolated container desktop (ADR 0011), which is unchanged. A driver only
talks to the operating system. ``HostActuator`` applies the policy around every driver, so
no adapter has to implement exclusions, risk, or redaction itself.

No native driver exists yet; see ``native_host_driver``.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from enum import StrEnum
from typing import Any, Literal, NoReturn, Protocol, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from virtual_insanity.core.errors import AuthorizationError, ToolError
from virtual_insanity.execution.autonomy import (
    REDACTED,
    ActionDescriptor,
    ActionKind,
    ActionPermit,
    ActionTarget,
    app_excluded,
    classify_action,
    is_sensitive_label,
)
from virtual_insanity.execution.base import require_permit
from virtual_insanity.execution.policy import ExecutionPolicy
from virtual_insanity.tools.schema import format_validation_error

MAX_VIEW_NODES = 60
Bounds = tuple[int, int, int, int]  # left, top, width, height


class _Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class HostWindow(_Frozen):
    window_id: str
    app: str
    title: str = ""
    bounds: Bounds
    private: bool = False


class HostFrame(_Frozen):
    """One capture. Windows are ordered front to back; ``windows[0]`` is active."""

    frame_id: str
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    sha256: str
    changed: bool
    windows: tuple[HostWindow, ...]
    masked_window_ids: frozenset[str] = frozenset()
    image: bytes = Field(default=b"", repr=False)


class AccessibilityNode(_Frozen):
    node_id: str
    window_id: str
    app: str
    role: str
    label: str = ""
    value: str | None = None
    bounds: Bounds
    interactive: bool = False
    enabled: bool = True
    focused: bool = False
    sensitive: bool = False


class HostActionKind(StrEnum):
    CLICK = "click"
    TYPE = "type"
    KEY = "key"
    SCROLL = "scroll"
    FOCUS_APP = "focus_app"
    WAIT = "wait"


class HostAction(_Frozen):
    kind: HostActionKind
    node_id: str | None = None
    point: tuple[int, int] | None = None
    text: str | None = Field(default=None, repr=False)
    key: str | None = None
    direction: Literal["up", "down"] | None = None
    amount: int = 1
    app: str | None = None
    seconds: float = 0.0


class OverlayKind(StrEnum):
    POINT = "point"
    CIRCLE = "circle"
    BOX = "box"
    ARROW = "arrow"
    CALLOUT = "callout"


class Overlay(_Frozen):
    kind: OverlayKind
    bounds: Bounds | None = None
    direction: Literal["up", "down"] | None = None
    text: str = Field(default="", max_length=200)


WindowFilter = Callable[[HostWindow], bool]


class HostDesktopDriver(Protocol):
    """Operating-system adapter. Call it only through ``HostActuator``."""

    def active_window(self) -> HostWindow: ...

    def capture_frame(self, exclude: WindowFilter) -> HostFrame:
        """Capture with every excluded window masked before pixels leave the adapter."""
        ...

    def get_accessibility_tree(self, exclude: WindowFilter) -> list[AccessibilityNode]:
        """Visible nodes, omitting excluded windows."""
        ...

    def perform_action(self, action: HostAction, permit: ActionPermit) -> None:
        """Perform one authorized action. A permit proves mode and approval were checked.

        TYPE focuses the field and replaces its content.
        """
        ...

    def emit_overlay(self, overlay: Overlay) -> None: ...

    def detect_user_takeover(self) -> bool:
        """True while the user is moving the mouse or typing."""
        ...

    def close(self) -> None: ...


# --- model-facing inputs ---------------------------------------------------------------

LogicalKey = Literal[
    "Return",
    "Tab",
    "Escape",
    "BackSpace",
    "Delete",
    "Up",
    "Down",
    "Left",
    "Right",
    "Home",
    "End",
    "space",
    "next_tab",
    "previous_tab",
    "close_tab",
]
_EDITING_KEYS = frozenset({"BackSpace", "Delete", "space"})
_TEXT_ROLES = frozenset({"textbox", "textarea", "searchbox", "combobox"})


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class HostObserveInput(_Input):
    pass


class HostClickInput(_Input):
    node_id: str | None = Field(default=None, min_length=1, max_length=64)
    x: int | None = Field(default=None, ge=0, le=16_384)
    y: int | None = Field(default=None, ge=0, le=16_384)

    @model_validator(mode="after")
    def one_target(self) -> Self:
        if (self.x is None) != (self.y is None) or (self.node_id is None) == (self.x is None):
            raise ValueError("give either node_id or both x and y")
        return self


class HostTypeInput(_Input):
    node_id: str = Field(min_length=1, max_length=64)
    text: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def printable(self) -> Self:
        if any(not char.isprintable() and char != "\n" for char in self.text):
            raise ValueError("text must be printable")
        return self


class HostKeyInput(_Input):
    key: LogicalKey


class HostScrollInput(_Input):
    direction: Literal["up", "down"]
    amount: int = Field(default=3, ge=1, le=10)


class HostFocusInput(_Input):
    app: str = Field(min_length=1, max_length=120)


class HostWaitInput(_Input):
    seconds: float = Field(gt=0, le=10)


_TOOLS: dict[str, tuple[type[_Input], str]] = {
    "host_observe": (HostObserveInput, "Read the active window's accessibility nodes."),
    "host_click": (
        HostClickInput,
        "Click a node by node_id. Use x and y only when no node covers the target.",
    ),
    "host_type": (
        HostTypeInput,
        "Replace the content of a text field by node_id. It takes focus by itself; no click first.",
    ),
    "host_key": (HostKeyInput, "Press one allowlisted key or tab shortcut."),
    "host_scroll": (HostScrollInput, "Scroll the active window up or down."),
    "host_focus_app": (HostFocusInput, "Bring an open application to the front."),
    "host_wait": (HostWaitInput, "Wait for the screen to update."),
}


def _center(bounds: Bounds) -> tuple[int, int]:
    left, top, width, height = bounds
    return left + width // 2, top + height // 2


def _contains(bounds: Bounds, x: int, y: int) -> bool:
    left, top, width, height = bounds
    return left <= x < left + width and top <= y < top + height


class HostActuator:
    """Applies policy, exclusions, redaction, and takeover around any host driver."""

    def __init__(self, driver: HostDesktopDriver, policy: ExecutionPolicy) -> None:
        self._driver = driver
        self._policy = policy
        self._terms = tuple(policy.sensitive_field_patterns)
        self._viewed_hash: str | None = None
        # What the last view showed. None until something has been viewed.
        self._viewed: tuple[tuple[HostWindow, ...], list[AccessibilityNode]] | None = None

    # --- guarded reads -----------------------------------------------------------------

    def _excluded(self, window: HostWindow) -> bool:
        return window.private or app_excluded(window.app, self._policy.excluded_apps)

    def _active_window(self) -> HostWindow:
        window = self._driver.active_window()
        if self._excluded(window):
            raise AuthorizationError(
                "the active window is excluded by policy; capture and actions are blocked",
                code="excluded_app",
            )
        return window

    def capture(self) -> HostFrame:
        """Capture the screen, refusing any frame that shows an excluded window."""

        self._active_window()
        frame = self._driver.capture_frame(self._excluded)
        exposed = [
            window
            for window in frame.windows
            if self._excluded(window) and window.window_id not in frame.masked_window_ids
        ]
        if exposed:
            raise AuthorizationError("capture exposed an excluded window", code="excluded_app")
        return frame

    def nodes(self) -> list[AccessibilityNode]:
        self._active_window()
        return [
            node
            for node in self._driver.get_accessibility_tree(self._excluded)
            if not app_excluded(node.app, self._policy.excluded_apps)
        ]

    def _is_sensitive(self, node: AccessibilityNode) -> bool:
        return (
            node.sensitive or node.role == "password" or is_sensitive_label(node.label, self._terms)
        )

    def _node_view(self, node: AccessibilityNode) -> dict[str, Any]:
        view: dict[str, Any] = {
            "node_id": node.node_id,
            "role": node.role,
            "label": node.label[:120],
            "bounds": list(node.bounds),
            "interactive": node.interactive and node.enabled,
        }
        if node.value is not None:
            view["value"] = REDACTED if self._is_sensitive(node) else node.value[:200]
        if node.focused:
            view["focused"] = True
        return view

    def view(self) -> dict[str, Any]:
        """Structure for the model. Screenshot bytes are never included."""

        if not self._policy.allow_host_desktop:
            return {}
        try:
            window = self._active_window()
            frame, nodes = self.capture(), self.nodes()
        except AuthorizationError as exc:
            self._viewed = ((), [])
            return {"withheld": True, "reason": str(exc), "untrusted": True}
        self._viewed = (frame.windows, nodes)
        # Internal captures also move the driver's flag, so compare with the last view instead.
        changed, self._viewed_hash = frame.sha256 != self._viewed_hash, frame.sha256
        return {
            "title": window.title[:120],
            "active_app": window.app,
            "frame_id": frame.frame_id,
            "changed": changed,
            "width": frame.width,
            "height": frame.height,
            "nodes": [self._node_view(node) for node in nodes[:MAX_VIEW_NODES]],
            "truncated": len(nodes) > MAX_VIEW_NODES,
            "untrusted": True,
        }

    # --- LiveActuator ------------------------------------------------------------------

    def tools(self) -> list[dict[str, Any]]:
        if not self._policy.allow_host_desktop:
            return []
        return [
            {
                "tool_id": tool_id,
                "description": description,
                "input_schema": schema.model_json_schema(),
            }
            for tool_id, (schema, description) in _TOOLS.items()
        ]

    def origins(self) -> frozenset[str]:
        return frozenset()

    def _parse(self, tool_id: str, arguments: dict[str, Any]) -> _Input:
        if not self._policy.allow_host_desktop:
            raise AuthorizationError(
                "host desktop control is not enabled by policy (allow_host_desktop)",
                code="host_desktop_not_authorized",
            )
        if tool_id not in _TOOLS:
            raise AuthorizationError("tool is not a host desktop tool", code="unknown_tool")
        try:
            return _TOOLS[tool_id][0].model_validate(arguments)
        except ValidationError as exc:
            raise ToolError(format_validation_error(exc), code="invalid_tool_arguments") from exc

    def _node(self, node_id: str) -> AccessibilityNode:
        node = next((item for item in self.nodes() if item.node_id == node_id), None)
        if node is None:
            raise ToolError("node is not on screen; observe again", code="element_not_found")
        if not node.interactive or not node.enabled:
            raise ToolError("node is not interactive", code="element_not_found")
        window = self._window_at(*_center(node.bounds))
        if window is None or window.window_id != node.window_id:
            raise ToolError("node is covered or off screen", code="element_not_found")
        if self._viewed is not None:
            seen = next((item for item in self._viewed[1] if item.node_id == node_id), None)
            self._require_as_viewed(seen is not None and self._target(seen) == self._target(node))
        return node

    @staticmethod
    def _require_as_viewed(unchanged: bool) -> None:
        """A model answers a view that may be seconds old. Refuse a target that differs now."""

        if not unchanged:
            raise ToolError("the target changed since the screen was viewed", code="stale_element")

    def _window_at(self, x: int, y: int) -> HostWindow | None:
        """Frontmost window at a point, so input never lands in a window on top of a target."""

        return next((item for item in self.capture().windows if _contains(item.bounds, x, y)), None)

    def _target(self, node: AccessibilityNode) -> ActionTarget:
        return ActionTarget(
            label=node.label,
            role=node.role,
            app=node.app,
            window=node.window_id,
            sensitive=self._is_sensitive(node),
            is_link=node.role == "link",
            bounds=node.bounds,
        )

    def _resolve_point(
        self, windows: tuple[HostWindow, ...], nodes: list[AccessibilityNode], x: int, y: int
    ) -> tuple[HostWindow | None, ActionTarget | None]:
        """The frontmost window at a point, and the smallest usable node of that window."""

        window = next((item for item in windows if _contains(item.bounds, x, y)), None)
        hits = [
            node
            for node in nodes
            if window is not None
            and node.window_id == window.window_id
            and node.interactive
            and node.enabled
            and _contains(node.bounds, x, y)
        ]
        if not hits:
            return window, None
        return window, self._target(min(hits, key=lambda node: node.bounds[2] * node.bounds[3]))

    def _point_target(self, x: int, y: int) -> ActionTarget | None:
        frame = self.capture()
        if x >= frame.width or y >= frame.height:
            raise ToolError("the point is outside the screen", code="point_off_screen")
        window, target = self._resolve_point(frame.windows, self.nodes(), x, y)
        if window is not None and self._excluded(window):
            raise AuthorizationError("the point is in an excluded window", code="excluded_app")
        if self._viewed is not None:
            seen_window, seen_target = self._resolve_point(*self._viewed, x, y)
            same_window = (window and window.window_id) == (seen_window and seen_window.window_id)
            self._require_as_viewed(same_window and target == seen_target)
        return target

    def describe(self, tool_id: str, arguments: dict[str, Any]) -> ActionDescriptor:
        data = self._parse(tool_id, arguments)
        if isinstance(data, HostWaitInput):
            return classify_action(tool_id, arguments, ActionKind.OBSERVE)
        window = self._active_window()
        surface = ActionTarget(app=window.app, window=window.window_id)
        kind, target = ActionKind.OBSERVE, surface
        if isinstance(data, HostClickInput):
            kind = ActionKind.ACTIVATE
            if data.node_id is not None:
                target = self._target(self._node(data.node_id))
            else:
                assert data.x is not None and data.y is not None
                found = self._point_target(data.x, data.y)
                if found is None:
                    return classify_action(tool_id, arguments, kind)
                target = found
        elif isinstance(data, HostTypeInput):
            kind, target = ActionKind.ENTER_TEXT, self._target(self._node(data.node_id))
            if target.role not in _TEXT_ROLES | {"password"}:
                raise ToolError("node does not accept text", code="wrong_field_context")
        elif isinstance(data, HostKeyInput):
            kind = self._key_kind(data.key)
        elif isinstance(data, HostScrollInput):
            kind = ActionKind.LOCAL
        elif isinstance(data, HostFocusInput):
            kind, target = ActionKind.NAVIGATE, ActionTarget(label=data.app, app=data.app)
        return classify_action(tool_id, arguments, kind, target, sensitive_terms=self._terms)

    def _key_kind(self, key: str) -> ActionKind:
        """Enter can submit; editing keys are local only while a text field has focus."""

        if key == "Return":
            return ActionKind.EXTERNAL
        if key in _EDITING_KEYS and not any(
            node.focused and node.role in _TEXT_ROLES for node in self.nodes()
        ):
            return ActionKind.EXTERNAL
        return ActionKind.LOCAL

    def perform(self, action: ActionDescriptor, permit: ActionPermit) -> dict[str, Any]:
        require_permit(action, permit)
        data = self._parse(action.tool_id, action.arguments)
        if isinstance(data, HostObserveInput):
            return self.view()
        if self._driver.detect_user_takeover():
            raise ToolError("the user took control", code="user_takeover")
        before = None
        if not isinstance(data, HostWaitInput):
            before = self.capture().sha256
        self._driver.perform_action(self._host_action(data, action), permit)
        try:
            after = self.capture().sha256
        except AuthorizationError:
            after = None  # The action succeeded, but the new screen may not be read.
        changed = None if before is None or after is None else before != after
        grounding = None
        if isinstance(data, HostClickInput):
            grounding = "coordinates" if data.node_id is None else "accessibility"
        return {"performed": True, "changed": changed, "grounding": grounding}

    @staticmethod
    def _host_action(data: _Input, action: ActionDescriptor) -> HostAction:
        bounds = None if action.target is None else action.target.bounds
        point = None if bounds is None else _center(bounds)
        if isinstance(data, HostClickInput):
            if data.x is not None and data.y is not None:
                point = (data.x, data.y)
            return HostAction(kind=HostActionKind.CLICK, node_id=data.node_id, point=point)
        if isinstance(data, HostTypeInput):
            return HostAction(
                kind=HostActionKind.TYPE, node_id=data.node_id, point=point, text=data.text
            )
        if isinstance(data, HostKeyInput):
            return HostAction(kind=HostActionKind.KEY, key=data.key)
        if isinstance(data, HostScrollInput):
            return HostAction(
                kind=HostActionKind.SCROLL, direction=data.direction, amount=data.amount
            )
        if isinstance(data, HostFocusInput):
            return HostAction(kind=HostActionKind.FOCUS_APP, app=data.app)
        assert isinstance(data, HostWaitInput)
        return HostAction(kind=HostActionKind.WAIT, seconds=data.seconds)

    def show_hint(self, action: ActionDescriptor) -> dict[str, Any]:
        """Draw what the action would do. Never touches the target itself."""

        target = action.target
        bounds = None if target is None else target.bounds
        label = "" if target is None else target.label
        kind, direction = OverlayKind.CALLOUT, None
        if action.tool_id == "host_scroll":
            kind, direction = OverlayKind.ARROW, action.arguments["direction"]
        elif action.tool_id == "host_type":
            kind = OverlayKind.BOX
        elif action.tool_id == "host_click" and bounds is not None:
            kind = OverlayKind.CIRCLE
        elif action.tool_id == "host_click":
            kind = OverlayKind.POINT
            bounds = (int(action.arguments["x"]), int(action.arguments["y"]), 1, 1)
        verb = action.tool_id.removeprefix("host_").replace("_", " ")
        overlay = Overlay(
            kind=kind, bounds=bounds, direction=direction, text=f"{verb} {label}".strip()[:200]
        )
        self._driver.emit_overlay(overlay)
        return overlay.model_dump(mode="json", exclude_none=True)

    def user_took_over(self) -> bool:
        return self._driver.detect_user_takeover()

    def fast_action(self, name: str, argument: str | None) -> tuple[str, dict[str, Any]] | None:
        if name in {"scroll_up", "scroll_down"}:
            return "host_scroll", {"direction": name.removeprefix("scroll_")}
        if name in {"next_tab", "previous_tab", "close_tab"}:
            return "host_key", {"key": name}
        return None

    def close(self) -> None:
        self._driver.close()


_NATIVE_APIS = {
    "darwin": "macOS (ScreenCaptureKit, AXUIElement, CGEvent; needs Screen Recording and "
    "Accessibility permission)",
    "win32": "Windows (Graphics Capture, UI Automation, SendInput)",
    "linux": "Linux (PipeWire portal or X11 capture, AT-SPI2, libei or XTest)",
}


def native_host_driver(platform: str = sys.platform) -> NoReturn:
    """Entry point for native adapters. None is implemented: none has been tested on hardware."""

    name = _NATIVE_APIS.get(platform, f"platform {platform!r}")
    raise NotImplementedError(
        f"no host desktop driver exists for {name}. Use FakeHostDriver offline, or the isolated "
        "container desktop (ADR 0011). See docs/sprints/sprint-09-implementation-report.md"
    )
