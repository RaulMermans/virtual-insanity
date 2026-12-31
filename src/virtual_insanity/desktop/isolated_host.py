"""A ``HostDesktopDriver`` for a throwaway X display inside a locked-down container.

It exists to test the driver contract before any native adapter: capture, coordinates, input,
receipts, and stopping. It cannot reach the operator's desktop. Nothing selects it
automatically, and passing its tests qualifies neither a native driver nor an actor.

Everything above the driver works in logical coordinates. Pixels are ``scale`` times larger,
as on a scaled native desktop, and this file is the only place that converts between them.
"""

from __future__ import annotations

import hashlib
import json
import struct
import subprocess
import threading
import time
import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from virtual_insanity.core.errors import AuthorizationError, ToolError, UnsupportedExecutionError
from virtual_insanity.desktop.host_driver import (
    AccessibilityNode,
    Bounds,
    HostAction,
    HostActionKind,
    HostFrame,
    HostWindow,
    Overlay,
    WindowFilter,
)
from virtual_insanity.desktop.worker import (
    DOCKERFILE_DIR,
    IMAGE_NAME,
    click_argv,
    docker_run_args,
    isolation_violations,
)
from virtual_insanity.execution.autonomy import ActionPermit, AutonomyMode

LOGICAL_SIZE = (1280, 800)
SCALES = (1.0, 1.5, 2.0)
TYPE_CHUNK = 8  # Characters sent between two looks at the stop signal.
_SETTLE_SECONDS = 0.2
_PNG = b"\x89PNG\r\n\x1a\n"
_START = (
    "mkdir -p /tmp/.X11-unix; Xvfb :99 -screen 0 ${VI_SIZE}x24 -nolisten tcp -ac & "
    "until xdotool getdisplaygeometry >/dev/null 2>&1; do sleep 0.05; done; openbox & "
    "until [ -s /tmp/host_form.py ]; do sleep 0.05; done; exec python3 /tmp/host_form.py"
)
_KEYS = {"next_tab": "ctrl+Tab", "previous_tab": "ctrl+shift+Tab", "close_tab": "ctrl+w"}


class ActionReceipt(BaseModel):
    """What was sent, where, and what the screen looked like around it. Never the text typed."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    sequence: int
    kind: HostActionKind
    display: str
    window_id: str
    permit_digest: str
    logical_point: tuple[int, int] | None
    pixel_point: tuple[int, int] | None
    characters_sent: int = 0
    before_sha256: str
    after_sha256: str | None
    outcome: Literal["performed", "stopped", "failed"]
    duration_ms: float


class IsolatedHostDriver:
    """Drives the test form. ``emergency_stop`` is safe from any thread."""

    def __init__(self, *, scale: float = 1.0) -> None:
        if scale not in SCALES:
            raise ValueError(f"scale must be one of {SCALES}")
        self.scale = scale
        self.pixel_size = (round(LOGICAL_SIZE[0] * scale), round(LOGICAL_SIZE[1] * scale))
        self.container = f"vi-host-{uuid.uuid4().hex[:12]}"
        self.display = f"{self.container}:99"
        self.receipts: list[ActionReceipt] = []
        self.overlays: list[Overlay] = []
        self._stop = threading.Event()
        self._closed = False
        self._pointer: tuple[int, int] | None = None
        self._last_hash: str | None = None
        self._frames = 0

    # --- lifecycle ---------------------------------------------------------------------

    def start(self, *, timeout_seconds: float = 20.0) -> None:
        width, height = self.pixel_size
        args = docker_run_args(
            name=self.container, apps=("fixture",), mission="demo", layout_seed=0
        )
        problems = isolation_violations(args)
        if args[-1] != IMAGE_NAME or problems:
            raise UnsupportedExecutionError(f"desktop isolation rejected: {problems}")
        options = ["-e", f"VI_SIZE={width}x{height}", "-e", f"VI_SCALE={self.scale}"]
        command = [*args[:-1], *options, "--entrypoint", "sh", IMAGE_NAME, "-c", _START]
        started = subprocess.run(command, capture_output=True, timeout=30, check=False)
        if started.returncode != 0:
            raise UnsupportedExecutionError("the isolated display did not start")
        try:
            app = (DOCKERFILE_DIR / "apps/host_form.py").read_bytes()
            script = "cat > /tmp/app.new && mv /tmp/app.new /tmp/host_form.py"
            self._exec("sh", "-c", script, stdin=app)
            deadline = time.monotonic() + timeout_seconds
            while time.monotonic() < deadline:
                try:
                    self._tree()
                    self.active_window()
                    break
                except ToolError:
                    time.sleep(0.1)
            else:
                raise UnsupportedExecutionError("the isolated display was not ready in time")
            size = self._exec("xdotool", "getdisplaygeometry").decode().split()
            if size != [str(width), str(height)]:
                raise UnsupportedExecutionError("the display has another size than requested")
            self._pointer = self._pointer_now()
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._stop.set()
        subprocess.run(
            ["docker", "rm", "-f", self.container], capture_output=True, timeout=30, check=False
        )

    def emergency_stop(self) -> None:
        """Send nothing more, and let go of anything held down. Only a new driver can act again."""

        self._stop.set()
        if not self._closed:
            self._exec("xdotool", "mouseup", "1", "keyup", "ctrl", "keyup", "shift", "keyup", "alt")

    def _exec(self, *argv: str, stdin: bytes | None = None) -> bytes:
        interactive = ["-i"] if stdin is not None else []
        try:
            done = subprocess.run(
                ["docker", "exec", *interactive, self.container, *argv],
                input=stdin,
                capture_output=True,
                timeout=10,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise ToolError("the isolated display did not answer", code="desktop_error") from exc
        if done.returncode != 0:
            raise ToolError(f"{argv[0]} failed on the isolated display", code="desktop_error")
        return done.stdout

    # --- coordinates -------------------------------------------------------------------

    def _logical(self, bounds: list[int]) -> Bounds:
        left, top, width, height = (round(value / self.scale) for value in bounds)
        return left, top, max(1, width), max(1, height)

    def to_pixels(self, point: tuple[int, int]) -> tuple[int, int]:
        """The middle of the logical pixel, so rounding never leaves a small target."""

        if not (0 <= point[0] < LOGICAL_SIZE[0] and 0 <= point[1] < LOGICAL_SIZE[1]):
            raise ToolError("the point is outside the display", code="invalid_tool_arguments")
        return int((point[0] + 0.5) * self.scale), int((point[1] + 0.5) * self.scale)

    # --- reads -------------------------------------------------------------------------

    def _tree(self) -> dict[str, Any]:
        tree: dict[str, Any] = json.loads(self._exec("cat", "/tmp/vi-tree.json"))
        return tree

    def _windows(self, tree: dict[str, Any]) -> tuple[HostWindow, ...]:
        return tuple(
            HostWindow(
                window_id=item["title"].lower(),
                app=item["title"],
                title=item["title"],
                bounds=self._logical(item["bounds"]),
            )
            for item in tree["windows"]
        )

    def active_window(self) -> HostWindow:
        window = self._windows(self._tree())[0]
        focused = self._exec("xdotool", "getactivewindow", "getwindowname").decode().strip()
        if focused != window.title:
            raise ToolError("the display and the app name different windows", code="desktop_error")
        return window

    def capture_frame(self, exclude: WindowFilter) -> HostFrame:
        tree = self._tree()
        image = self._exec("sh", "-c", "scrot -o /tmp/f.png && cat /tmp/f.png")
        if image[:8] != _PNG or struct.unpack(">II", image[16:24]) != self.pixel_size:
            raise ToolError("the capture has another size than the display", code="desktop_error")
        windows = self._windows(tree)
        hidden = frozenset(window.window_id for window in windows if exclude(window))
        digest = hashlib.sha256(image).hexdigest()
        changed, self._last_hash = digest != self._last_hash, digest
        self._frames += 1
        return HostFrame(
            frame_id=f"{self.container}-{self._frames:04d}",
            width=LOGICAL_SIZE[0],
            height=LOGICAL_SIZE[1],
            sha256=digest,
            changed=changed,
            windows=windows,
            masked_window_ids=hidden,
            # shortcut: no pixels at all while an excluded window is open; mask only that window
            # when a model has to read this display's screenshots.
            image=b"" if hidden else image,
        )

    def get_accessibility_tree(self, exclude: WindowFilter) -> list[AccessibilityNode]:
        tree = self._tree()
        form = next(window for window in self._windows(tree) if window.app == "Form")
        if exclude(form):
            return []
        return [
            AccessibilityNode(
                node_id=item["id"],
                window_id=form.window_id,
                app=form.app,
                role=item["role"],
                label=item["label"],
                value=item["value"],
                bounds=self._logical(item["bounds"]),
                interactive=item["role"] != "text",
                focused=item["focused"],
            )
            for item in tree["nodes"]
        ]

    def journal(self) -> dict[str, Any]:
        """What the app received. For tests: the driver itself never reads it."""

        events: dict[str, Any] = json.loads(self._exec("cat", "/tmp/vi-journal.json"))
        return events

    def _pointer_now(self) -> tuple[int, int]:
        fields = self._exec("xdotool", "getmouselocation", "--shell").decode().split()
        found = dict(field.split("=", 1) for field in fields)
        return int(found["X"]), int(found["Y"])

    def detect_user_takeover(self) -> bool:
        """True once for every time the pointer is not where this driver left it."""

        if self._closed or self._pointer is None:
            return False
        now = self._pointer_now()
        moved, self._pointer = now != self._pointer, now
        return moved

    # --- actions -----------------------------------------------------------------------

    def perform_action(self, action: HostAction, permit: ActionPermit) -> None:
        if not isinstance(permit, ActionPermit):
            raise AuthorizationError("host action needs a permit", code="approval_invalid")
        if permit.mode in {AutonomyMode.DRY_RUN, AutonomyMode.GUIDE}:
            raise AuthorizationError("this mode may not act", code="autonomy_restricted")
        self._require_running()
        started = time.monotonic()
        window = self.active_window()
        before = self.capture_frame(lambda _: False).sha256
        pixel = None if action.point is None else self.to_pixels(action.point)
        outcome: Literal["performed", "stopped", "failed"] = "failed"
        sent = 0
        after: str | None = None
        try:
            self._require_running()
            if action.kind is HostActionKind.CLICK:
                self._click(pixel)
            elif action.kind is HostActionKind.TYPE:
                self._click(pixel)
                # Not ctrl+a: some toolkits read it as "go to the start of the line".
                self._exec("xdotool", "key", "--clearmodifiers", "ctrl+End", "ctrl+shift+Home")
                for start in range(0, len(action.text or ""), TYPE_CHUNK):
                    self._require_running()
                    chunk = (action.text or "")[start : start + TYPE_CHUNK]
                    self._exec("xdotool", "type", "--clearmodifiers", "--delay", "4", "--", chunk)
                    sent += len(chunk)
            elif action.kind is HostActionKind.KEY and action.key is not None:
                key = _KEYS.get(action.key, action.key)
                self._exec("xdotool", "key", "--clearmodifiers", key)
            elif action.kind is HostActionKind.SCROLL:
                button = "4" if action.direction == "up" else "5"
                self._exec("xdotool", "click", "--repeat", str(action.amount), button)
            elif action.kind is HostActionKind.FOCUS_APP and action.app is not None:
                if action.app not in {item.app for item in self._windows(self._tree())}:
                    raise ToolError("application is not open", code="element_not_found")
                self._exec("xdotool", "search", "--name", f"^{action.app}$", "windowactivate")
            elif action.kind is HostActionKind.WAIT:
                self._stop.wait(action.seconds)
            self._require_running()
            self._stop.wait(_SETTLE_SECONDS)
            after = self.capture_frame(lambda _: False).sha256
            outcome = "performed"
        except ToolError as exc:
            if exc.code == "operation_cancelled":
                outcome = "stopped"
            raise
        finally:
            self.receipts.append(
                ActionReceipt(
                    sequence=len(self.receipts) + 1,
                    kind=action.kind,
                    display=self.display,
                    window_id=window.window_id,
                    permit_digest=permit.digest,
                    logical_point=action.point,
                    pixel_point=pixel,
                    characters_sent=sent,
                    before_sha256=before,
                    after_sha256=after,
                    outcome=outcome,
                    duration_ms=round((time.monotonic() - started) * 1000, 1),
                )
            )

    def _require_running(self) -> None:
        if self._stop.is_set():
            raise ToolError("the driver was stopped", code="operation_cancelled")

    def _click(self, pixel: tuple[int, int] | None) -> None:
        if pixel is None:
            raise ToolError("the action needs a point", code="invalid_tool_arguments")
        self._require_running()
        self._exec(*click_argv(*pixel))
        self._pointer = pixel

    def emit_overlay(self, overlay: Overlay) -> None:
        self.overlays.append(overlay)
