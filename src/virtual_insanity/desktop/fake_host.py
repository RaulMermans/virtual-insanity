"""In-memory host desktop for tests, demos, and ``make live-smoke``. Never touches a screen."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass, field

from virtual_insanity.core.errors import AuthorizationError, ToolError
from virtual_insanity.desktop.host_driver import (
    AccessibilityNode,
    HostAction,
    HostActionKind,
    HostFrame,
    HostWindow,
    Overlay,
    WindowFilter,
)
from virtual_insanity.execution.autonomy import ActionPermit, AutonomyMode


@dataclass
class FakeHostDriver:
    """Windows are ordered front to back. ``on_click`` scripts how the fake reacts."""

    windows: list[HostWindow]
    nodes: list[AccessibilityNode] = field(default_factory=list)
    on_click: dict[str, Callable[[FakeHostDriver], None]] = field(default_factory=dict)
    width: int = 1280
    height: int = 800
    # Simulates a broken adapter that forgets to mask excluded windows.
    leaks_excluded_windows: bool = False

    actions: list[HostAction] = field(default_factory=list, init=False)
    permits: list[ActionPermit] = field(default_factory=list, init=False)
    overlays: list[Overlay] = field(default_factory=list, init=False)
    calls: list[str] = field(default_factory=list, init=False)
    scroll_offset: int = field(default=0, init=False)
    user_active: bool = field(default=False, init=False)
    closed: bool = field(default=False, init=False)
    _last_hash: str | None = field(default=None, init=False)
    _frames: int = field(default=0, init=False)

    # --- test controls -----------------------------------------------------------------

    def user_moves_mouse(self) -> None:
        self.user_active = True

    def user_stops(self) -> None:
        self.user_active = False

    def update_node(self, node_id: str, **changes: object) -> None:
        self.nodes = [
            node.model_copy(update=changes) if node.node_id == node_id else node
            for node in self.nodes
        ]

    def activate(self, app: str) -> None:
        window = next((item for item in self.windows if item.app == app), None)
        if window is None:
            raise ToolError("application is not open", code="element_not_found")
        self.windows = [window, *(item for item in self.windows if item is not window)]

    # --- HostDesktopDriver -------------------------------------------------------------

    def _record(self, call: str) -> None:
        if self.closed:
            raise ToolError("host driver is closed", code="desktop_error")
        self.calls.append(call)

    def active_window(self) -> HostWindow:
        self._record("active_window")
        return self.windows[0]

    def capture_frame(self, exclude: WindowFilter) -> HostFrame:
        self._record("capture_frame")
        masked = frozenset(
            window.window_id
            for window in self.windows
            if exclude(window) and not self.leaks_excluded_windows
        )
        visible = [node for node in self.nodes if node.window_id not in masked]
        pixels = repr((self.windows, masked, visible, self.scroll_offset)).encode()
        digest = hashlib.sha256(pixels).hexdigest()
        changed, self._last_hash = digest != self._last_hash, digest
        self._frames += 1
        return HostFrame(
            frame_id=f"frame-{self._frames:04d}",
            width=self.width,
            height=self.height,
            sha256=digest,
            changed=changed,
            windows=tuple(self.windows),
            masked_window_ids=masked,
            image=pixels,
        )

    def get_accessibility_tree(self, exclude: WindowFilter) -> list[AccessibilityNode]:
        self._record("get_accessibility_tree")
        hidden = {window.window_id for window in self.windows if exclude(window)}
        return [node for node in self.nodes if node.window_id not in hidden]

    def perform_action(self, action: HostAction, permit: ActionPermit) -> None:
        self._record(f"perform:{action.kind.value}")
        if not isinstance(permit, ActionPermit):
            raise AuthorizationError("host action needs a permit", code="approval_invalid")
        if action.kind is not HostActionKind.WAIT and permit.mode in {
            AutonomyMode.DRY_RUN,
            AutonomyMode.GUIDE,
        }:
            raise AuthorizationError("this mode may not act", code="autonomy_restricted")
        self.actions.append(action)
        self.permits.append(permit)
        if action.kind is HostActionKind.TYPE and action.node_id is not None:
            self.update_node(action.node_id, value=action.text)
        elif action.kind is HostActionKind.SCROLL:
            self.scroll_offset += action.amount if action.direction == "down" else -action.amount
        elif action.kind is HostActionKind.FOCUS_APP and action.app is not None:
            self.activate(action.app)
        elif action.kind is HostActionKind.CLICK and action.node_id in self.on_click:
            self.on_click[action.node_id](self)

    def emit_overlay(self, overlay: Overlay) -> None:
        self._record(f"overlay:{overlay.kind.value}")
        self.overlays.append(overlay)

    def detect_user_takeover(self) -> bool:
        return self.user_active

    def close(self) -> None:
        self.closed = True


def demo_desktop() -> FakeHostDriver:
    """A notes app with a harmless button, a Send button, and an excluded password manager."""

    def node(
        node_id: str, role: str, label: str, top: int, value: str | None = None
    ) -> AccessibilityNode:
        return AccessibilityNode(
            node_id=node_id,
            window_id="notes",
            app="Notes",
            role=role,
            label=label,
            value=value,
            bounds=(40, top, 200, 40),
            interactive=True,
        )

    return FakeHostDriver(
        windows=[
            HostWindow(window_id="notes", app="Notes", title="Draft", bounds=(0, 0, 800, 600)),
            HostWindow(window_id="vault", app="1Password", bounds=(850, 0, 400, 600)),
        ],
        nodes=[
            node("body", "textbox", "Note body", 100, ""),
            node("bold", "button", "Bold", 160),
            node("send", "button", "Send", 220),
            node("style", "text", "Style", 280, "plain"),
        ],
        on_click={"bold": lambda fake: fake.update_node("style", value="bold")},
    )
