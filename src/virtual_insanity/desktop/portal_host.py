"""A ``HostDesktopDriver`` for one window that the operator shares through the GNOME portals.

Experimental, and tested only inside a container that runs GNOME without a screen. Nothing
selects it, only scripts may use it, and the caller must name the helper command, so no default
reaches the operator's desktop. The operator picks the window and allows control in GNOME's own
dialog at every start; nothing is remembered.

Sharing one window limits what is seen, not where input goes. So this driver refuses points
outside the window, and refuses everything while another window is in front.
"""

from __future__ import annotations

import base64
import hashlib
import json
import subprocess
import threading
import time
from collections.abc import Sequence
from typing import Any, Literal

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
from virtual_insanity.desktop.isolated_host import TYPE_CHUNK, ActionReceipt
from virtual_insanity.execution.autonomy import ActionPermit, AutonomyMode

WINDOW_ID = "shared"
_SETTLE_SECONDS = 0.2
_ANSWER_SECONDS = 15.0
_FRONT_SECONDS = 3.0
_REFUSALS = {
    "refused": ("the operator did not share a window", "host_desktop_not_authorized"),
    "revoked": ("the operator ended the sharing", "operation_cancelled"),
    "takeover": ("the user took control", "user_takeover"),
}


class PortalHostDriver:
    """Drives one shared window of ``app``. ``emergency_stop`` is safe from any thread."""

    scripted_only = True

    def __init__(self, *, app: str, command: Sequence[str]) -> None:
        """``command`` starts ``portal_screen.py`` in the GNOME session to control."""

        self.app = app
        self.receipts: list[ActionReceipt] = []
        self.overlays: list[Overlay] = []
        self.control = False
        self._command = list(command)
        self._helper: subprocess.Popen[bytes] | None = None
        self._asking = threading.Lock()
        self._stop = threading.Event()
        self._closed = False
        self._size = (0, 0)
        self._last_hash: str | None = None
        self._frames = 0

    # --- lifecycle ---------------------------------------------------------------------

    def start(self, *, consent_seconds: float = 60.0) -> None:
        """Ask the operator. Raises if they refuse or do not answer in time."""

        self._helper = subprocess.Popen(
            self._command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        try:
            given = self._ask(
                "start", limit=consent_seconds + 30, app=self.app, wait=consent_seconds
            )
        except BaseException:
            self.close()
            raise
        self.control = bool(given["control"])
        self._size = (int(given["size"][0]), int(given["size"][1]))
        end = time.monotonic() + (_FRONT_SECONDS if self.control else 0)
        while not self._ask("see")["active"] and time.monotonic() < end:
            time.sleep(0.1)  # The window comes back to the front after the dialog closes.

    def close(self) -> None:
        self._stop.set()
        self._closed = True
        helper = self._helper
        if helper is None:
            return
        # The end of its input tells the helper to close the session and let go of every key.
        try:
            helper.communicate(timeout=5)
        except (subprocess.TimeoutExpired, ValueError):
            helper.kill()
            helper.wait()

    def emergency_stop(self) -> None:
        """Send nothing more and end the sharing. Only a new driver can act again."""

        self._stop.set()
        with self._asking:  # The chunk in flight is at most a few keys.
            self.close()

    def _ask(self, do: str, *, limit: float = _ANSWER_SECONDS, **request: Any) -> dict[str, Any]:
        with self._asking:
            helper = self._helper
            if self._closed or helper is None:
                raise ToolError("the driver is closed", code="desktop_error")
            assert helper.stdin is not None and helper.stdout is not None
            timer = threading.Timer(limit, helper.kill)
            timer.start()
            try:
                helper.stdin.write(json.dumps({"do": do, **request}).encode() + b"\n")
                helper.stdin.flush()
                status, size = helper.stdout.readline().decode().split()
                data: dict[str, Any] = json.loads(helper.stdout.read(int(size)))
            except (OSError, ValueError) as exc:
                raise ToolError("the shared window did not answer", code="desktop_error") from exc
            finally:
                timer.cancel()
        if status != "ok":
            message, code = _REFUSALS.get(status, ("the shared window failed", "desktop_error"))
            raise ToolError(message, code=code)
        return data

    # --- reads -------------------------------------------------------------------------

    def _see(self) -> dict[str, Any]:
        seen = self._ask("see")
        if not seen["matched"]:
            raise ToolError("the shared window cannot be identified", code="desktop_error")
        return seen

    def _window(self, seen: dict[str, Any]) -> HostWindow:
        left, top, width, height = seen["bounds"]
        return HostWindow(window_id=WINDOW_ID, app=self.app, bounds=(left, top, width, height))

    def active_window(self) -> HostWindow:
        seen = self._see()
        if self.control and not seen["active"]:
            # Keys follow the focus, not the shared window.
            raise ToolError("another window is in front of the shared one", code="desktop_error")
        return self._window(seen)

    def capture_frame(self, exclude: WindowFilter) -> HostFrame:
        seen = self._see()
        window = self._window(seen)
        if exclude(window):
            raise AuthorizationError("the shared window is excluded", code="excluded_app")
        image = base64.b64decode(seen["image"])
        digest = hashlib.sha256(image).hexdigest()
        changed, self._last_hash = digest != self._last_hash, digest
        self._frames += 1
        return HostFrame(
            frame_id=f"portal-{self._frames:04d}",
            width=self._size[0],
            height=self._size[1],
            sha256=digest,
            changed=changed,
            windows=(window,),
            image=image,
        )

    def get_accessibility_tree(self, exclude: WindowFilter) -> list[AccessibilityNode]:
        seen = self._see()
        if exclude(self._window(seen)):
            return []
        return [
            AccessibilityNode(
                node_id=item["id"],
                window_id=WINDOW_ID,
                app=self.app,
                role=item["role"],
                label=item["label"],
                value=item["value"],
                bounds=tuple(item["bounds"] or (0, 0, 1, 1)),
                enabled=item["enabled"],
                focused=item["focused"],
                sensitive=item["role"] == "password",
                interactive=item["role"] != "text" and item["bounds"] is not None,
            )
            for item in seen["nodes"]
        ]

    def detect_user_takeover(self) -> bool:
        return not self._closed and bool(self._ask("takeover")["used"])

    # --- actions -----------------------------------------------------------------------

    def perform_action(self, action: HostAction, permit: ActionPermit) -> None:
        if not isinstance(permit, ActionPermit):
            raise AuthorizationError("host action needs a permit", code="approval_invalid")
        if permit.mode in {AutonomyMode.DRY_RUN, AutonomyMode.GUIDE}:
            raise AuthorizationError("this mode may not act", code="autonomy_restricted")
        if not self.control:
            raise AuthorizationError("the operator allowed viewing only", code="view_only")
        self._require_running()
        started = time.monotonic()
        left, top, width, height = self.active_window().bounds
        before = self.capture_frame(lambda _: False).sha256
        point = action.point
        if point is not None and not (
            left <= point[0] < left + width and top <= point[1] < top + height
        ):
            raise ToolError("the point is outside the shared window", code="point_off_screen")
        outcome: Literal["performed", "stopped", "failed"] = "failed"
        sent, after = 0, None
        try:
            if action.kind in {HostActionKind.CLICK, HostActionKind.TYPE}:
                if point is None:
                    raise ToolError("the action needs a point", code="invalid_tool_arguments")
                self._input("click", point=point)
            if action.kind is HostActionKind.TYPE:
                self._input("clear")
                for start in range(0, len(action.text or ""), TYPE_CHUNK):
                    chunk = (action.text or "")[start : start + TYPE_CHUNK]
                    self._input("text", text=chunk)
                    sent += len(chunk)
            elif action.kind is HostActionKind.KEY:
                self._input("key", key=action.key)
            elif action.kind is HostActionKind.SCROLL:
                self._input("scroll", direction=action.direction, amount=action.amount)
            elif action.kind is HostActionKind.FOCUS_APP and action.app != self.app:
                raise ToolError("only the shared window is available", code="element_not_found")
            elif action.kind is HostActionKind.WAIT:
                self._stop.wait(action.seconds)
            self._require_running()
            self._stop.wait(_SETTLE_SECONDS)
            after = self.capture_frame(lambda _: False).sha256
            if action.kind is HostActionKind.TYPE:
                self._require_typed(action)
            outcome = "performed"
        except ToolError as exc:
            if exc.code in {"operation_cancelled", "user_takeover"}:
                outcome = "stopped"
            raise
        finally:
            self.receipts.append(
                ActionReceipt(
                    sequence=len(self.receipts) + 1,
                    kind=action.kind,
                    display="portal",
                    window_id=WINDOW_ID,
                    permit_digest=permit.digest,
                    logical_point=point,
                    pixel_point=None,  # The portal takes logical points.
                    characters_sent=sent,
                    before_sha256=before,
                    after_sha256=after,
                    outcome=outcome,
                    duration_ms=round((time.monotonic() - started) * 1000, 1),
                )
            )

    def _require_typed(self, action: HostAction) -> None:
        """A letter that the keyboard layout lacks is accepted by the portal and then lost."""

        nodes = self.get_accessibility_tree(lambda _: False)
        field = next((node for node in nodes if node.node_id == action.node_id), None)
        if field is None or field.value != action.text:
            raise ToolError(
                "the field does not show exactly the text that was sent; read it again",
                code="text_not_entered",
            )

    def _require_running(self) -> None:
        if self._stop.is_set():
            raise ToolError("the driver was stopped", code="operation_cancelled")

    def _input(self, kind: str, **request: Any) -> None:
        self._require_running()
        self._ask("act", kind=kind, **request)

    def emit_overlay(self, overlay: Overlay) -> None:
        self.overlays.append(overlay)
