"""A ``HostDesktopDriver`` for a throwaway X display inside a locked-down container.

Windows come from the X server and controls from the accessibility bus, so it works with
applications that know nothing about it. It cannot reach the operator's desktop. Nothing
selects it automatically. Only scripts may use it, or a model with an ``ActorQualification``.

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
from collections.abc import Callable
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
    HOST_IMAGE_NAME,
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
_READ_SECONDS = 10.0
_BUS = "unix:path=/tmp/rt/bus"
_START = (
    "mkdir -p /tmp/.X11-unix /tmp/rt; chmod 700 /tmp/rt; "
    "Xvfb :99 -screen 0 ${VI_SIZE}x24 -nolisten tcp -ac & "
    "until xdotool getdisplaygeometry >/dev/null 2>&1; do sleep 0.05; done; "
    f"dbus-daemon --session --address={_BUS} --fork; openbox & "
    "/usr/libexec/at-spi-bus-launcher --launch-immediately & exec sleep infinity"
)
NOTE = "/tmp/note.txt"
# What may be opened, and the window name to wait for. Nothing else can be started.
APPS = {
    "form3": (["python3", "/tmp/host_form.py", "3", "Form"], "Form"),
    "form4": (["python3", "/tmp/host_form.py", "4", "Form"], "Form"),
    "vault": (["python3", "/tmp/host_form.py", "vault"], "Vault"),
    "mousepad": (["mousepad"], "Mousepad"),
    "note": (["mousepad", NOTE], "Mousepad"),  # An existing file, so Save asks for no name.
}
_PLACES = {"Form": (60, 40), "Mousepad": (60, 40), "Vault": (900, 100)}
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
    """Drives the applications it opened. ``emergency_stop`` is safe from any thread."""

    # The SDK refuses a real model unless the caller passes a matching ActorQualification.
    scripted_only = True

    def __init__(
        self, *, scale: float = 1.0, apps: tuple[str, ...] = ("form3", "vault"), note: str = ""
    ) -> None:
        if scale not in SCALES:
            raise ValueError(f"scale must be one of {SCALES}")
        if not apps or not set(apps) <= set(APPS):
            raise ValueError(f"apps must be some of {sorted(APPS)}")
        self.apps = apps
        self._note = note
        self.scale = scale
        self.pixel_size = (round(LOGICAL_SIZE[0] * scale), round(LOGICAL_SIZE[1] * scale))
        self.container = f"vi-host-{uuid.uuid4().hex[:12]}"
        self.display = f"{self.container}:99"
        self.receipts: list[ActionReceipt] = []
        self.overlays: list[Overlay] = []
        self._stop = threading.Event()
        self._closed = False
        self._last_input: float | None = None
        self._reader: subprocess.Popen[bytes] | None = None
        self._reading = threading.Lock()
        self._last_hash: str | None = None
        self._frames = 0

    @staticmethod
    def image_id() -> str | None:
        """Identity of the image that would run now. None if it is not built."""

        found = subprocess.run(
            ["docker", "image", "inspect", "--format", "{{.Id}}", HOST_IMAGE_NAME],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        return found.stdout.strip() or None

    # --- lifecycle ---------------------------------------------------------------------

    def start(self, *, timeout_seconds: float = 20.0) -> None:
        width, height = self.pixel_size
        args = docker_run_args(
            name=self.container, apps=("fixture",), mission="demo", layout_seed=0
        )
        problems = isolation_violations(args)
        if args[-1] != IMAGE_NAME or problems:
            raise UnsupportedExecutionError(f"desktop isolation rejected: {problems}")
        # Toolkits scale by whole numbers themselves; 150% is a larger layout, as with big fonts.
        whole = self.scale == int(self.scale)
        env = {
            "VI_SIZE": f"{width}x{height}",
            "VI_LAYOUT": "1" if whole else str(self.scale),
            "GDK_SCALE": str(int(self.scale)) if whole else "1",
            "GDK_BACKEND": "x11",
            "GSK_RENDERER": "cairo",
            "GTK_A11Y": "atspi",
            "XDG_RUNTIME_DIR": "/tmp/rt",
            "DBUS_SESSION_BUS_ADDRESS": _BUS,
        }
        options = [part for key, value in env.items() for part in ("-e", f"{key}={value}")]
        command = [*args[:-1], *options, "--entrypoint", "sh", HOST_IMAGE_NAME, "-c", _START]
        started = subprocess.run(command, capture_output=True, timeout=30, check=False)
        if started.returncode != 0:
            raise UnsupportedExecutionError("the isolated display did not start")
        try:
            deadline = time.monotonic() + timeout_seconds
            for name in ("a11y_roles.py", "host_screen.py", "host_form.py"):
                program = (DOCKERFILE_DIR / "apps" / name).read_bytes()
                self._exec("sh", "-c", f"cat > /tmp/{name}", stdin=program)
            self._until(lambda: self._screen()["size"] == [width, height], deadline)
            self._exec("sh", "-c", f"cat > {NOTE}", stdin=self._note.encode())
            for app in self.apps:
                argv, title = APPS[app]
                subprocess.run(
                    ["docker", "exec", "-d", self.container, *argv],
                    capture_output=True,
                    timeout=10,
                    check=True,
                )
                window = self._opened(title, deadline)
                x, y = (str(round(part * self.scale)) for part in _PLACES[title])
                self._exec("xdotool", "windowmove", window.window_id, x, y)
            front = self._opened(APPS[self.apps[0]][1], deadline)

            def in_front() -> bool:
                # Asked again each time: a window manager that is still starting ignores it.
                self._exec("xdotool", "windowactivate", front.window_id)
                return self.active_window().window_id == front.window_id

            self._until(in_front, deadline)
            self._until(lambda: bool(self.get_accessibility_tree(lambda _: False)), deadline)
            self._last_input = time.monotonic()
        except BaseException:
            self.close()
            raise

    def _opened(self, app: str, deadline: float) -> HostWindow:
        self._until(lambda: self._find(app) is not None, deadline)
        window = self._find(app)
        if window is None:
            raise UnsupportedExecutionError("an application closed while it was starting")
        return window

    @staticmethod
    def _until(ready: Callable[[], bool], deadline: float) -> None:
        while True:
            try:
                if ready():
                    return
            except ToolError:
                pass
            if time.monotonic() > deadline:
                raise UnsupportedExecutionError("the isolated display was not ready in time")
            time.sleep(0.05)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._stop.set()
        if self._reader is not None:
            self._reader.kill()
            self._reader.communicate()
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

    def _ask(self, do: str, **request: Any) -> tuple[str, bytes]:
        """One question to host_screen.py, which keeps running between questions."""

        with self._reading:
            if self._closed:
                raise ToolError("the driver is closed", code="desktop_error")
            if self._reader is None or self._reader.poll() is not None:
                self._reader = subprocess.Popen(
                    ["docker", "exec", "-i", self.container, "python3", "/tmp/host_screen.py"],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                )
            reader = self._reader
            assert reader.stdin is not None and reader.stdout is not None
            limit = threading.Timer(_READ_SECONDS, reader.kill)
            limit.start()
            try:
                reader.stdin.write(json.dumps({"do": do, **request}).encode() + b"\n")
                reader.stdin.flush()
                status, size = reader.stdout.readline().decode().split()
                data = reader.stdout.read(int(size))
                if len(data) != int(size):
                    raise ValueError("the answer was cut off")
            except (OSError, ValueError) as exc:
                reader.kill()  # The next question starts a new one.
                raise ToolError("the display could not be read", code="desktop_error") from exc
            finally:
                limit.cancel()
        return status, data

    def _input(self, *argv: str) -> None:
        """Input this driver sends. The time is noted so it is not taken for the operator's."""

        try:
            self._exec(*argv)
        finally:
            self._last_input = time.monotonic()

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

    def _screen(self) -> dict[str, Any]:
        found: dict[str, Any] = json.loads(self._ask("windows")[1])
        return found

    def _windows(self, screen: dict[str, Any]) -> tuple[HostWindow, ...]:
        return tuple(
            HostWindow(
                window_id=item["id"],
                app=item["app"],
                title=item["title"],
                bounds=self._logical(item["bounds"]),
            )
            for item in screen["windows"]
        )

    def _find(self, app: str) -> HostWindow | None:
        return next((item for item in self._windows(self._screen()) if item.app == app), None)

    def active_window(self) -> HostWindow:
        screen = self._screen()
        for window in self._windows(screen):
            if window.window_id == screen["active"]:
                return window
        raise ToolError("no window is active on the display", code="desktop_error")

    def capture_frame(self, exclude: WindowFilter) -> HostFrame:
        for _ in range(3):
            screen = self._screen()
            windows = self._windows(screen)
            hidden = frozenset(window.window_id for window in windows if exclude(window))
            if hidden:
                # A menu or dialog without a known owner may belong to the excluded application.
                hidden |= {window.window_id for window in windows if window.app == "unknown"}
            status, image = self._ask("shot", seen=screen["windows"], hide=sorted(hidden))
            if status == "ok":
                break
        else:
            raise ToolError("the windows kept changing during the capture", code="desktop_error")
        if image[:8] != _PNG or struct.unpack(">II", image[16:24]) != self.pixel_size:
            raise ToolError("the capture has another size than the display", code="desktop_error")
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
            image=image,
        )

    def get_accessibility_tree(self, exclude: WindowFilter) -> list[AccessibilityNode]:
        screen = self._screen()
        skipped = [item.window_id for item in self._windows(screen) if exclude(item)]
        rows = json.loads(self._ask("tree", skip=skipped)[1])
        return [
            AccessibilityNode(
                node_id=row["id"],
                window_id=row["window"],
                app=row["app"],
                role=row["role"],
                label=row["label"],
                value=row["value"],
                bounds=self._logical(row["bounds"]),
                # Without a position that holds up, a control is shown but cannot be used.
                interactive=row["usable"] and row["role"] != "text",
                enabled=row["enabled"],
                focused=row["focused"],
                sensitive=row["role"] == "password",
            )
            for row in rows
        ]

    def journal(self, title: str = "Form") -> dict[str, Any]:
        """What the test form received. For tests: the driver itself never reads it."""

        events: dict[str, Any] = json.loads(self._exec("cat", f"/tmp/vi-journal-{title}.json"))
        return events

    def note(self) -> str:
        """What the editor wrote to disk. For tests: the driver itself never reads it."""

        return self._exec("cat", NOTE).decode("utf-8", "replace")

    def detect_user_takeover(self) -> bool:
        """True when a key or the pointer was used after the last input this driver sent."""

        if self._closed or self._last_input is None:
            return False
        # Taken before the question, so our own input is always older than this.
        quiet_ms = (time.monotonic() - self._last_input) * 1000
        used = bool(self._screen()["idle_ms"] < quiet_ms)
        if used:
            self._last_input = time.monotonic()
        return used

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
                self._input("xdotool", "key", "--clearmodifiers", "ctrl+End", "ctrl+shift+Home")
                for start in range(0, len(action.text or ""), TYPE_CHUNK):
                    self._require_running()
                    chunk = (action.text or "")[start : start + TYPE_CHUNK]
                    self._input("xdotool", "type", "--clearmodifiers", "--delay", "4", "--", chunk)
                    sent += len(chunk)
            elif action.kind is HostActionKind.KEY and action.key is not None:
                key = _KEYS.get(action.key, action.key)
                self._input("xdotool", "key", "--clearmodifiers", key)
            elif action.kind is HostActionKind.SCROLL:
                button = "4" if action.direction == "up" else "5"
                self._input("xdotool", "click", "--repeat", str(action.amount), button)
            elif action.kind is HostActionKind.FOCUS_APP and action.app is not None:
                target = self._find(action.app)
                if target is None:
                    raise ToolError("application is not open", code="element_not_found")
                self._input("xdotool", "windowactivate", target.window_id)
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
        self._input(*click_argv(*pixel))

    def emit_overlay(self, overlay: Overlay) -> None:
        self.overlays.append(overlay)
