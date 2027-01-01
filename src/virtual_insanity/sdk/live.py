"""Public handle for one interactive live session.

The session runs on a background thread, so the caller can read events, steer, approve, and
cancel while the model works. Create one with ``VirtualInsanity.create_live_session``.
"""

from __future__ import annotations

import atexit
import threading
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Self

from pydantic import ValidationError

from virtual_insanity.browser.attachment import BrowserAttachment
from virtual_insanity.browser.session import BrowserSession, validate_fixture_root
from virtual_insanity.core.contracts import MAX_OBJECTIVE_LENGTH
from virtual_insanity.core.errors import (
    AuthorizationError,
    MissionValidationError,
    UnsupportedExecutionError,
    VirtualInsanityError,
)
from virtual_insanity.core.fast_path import FastCommandName
from virtual_insanity.core.live_session import (
    TERMINAL_STATES,
    LiveEvent,
    LiveResult,
    LiveSession,
    ScreenCheck,
    SessionState,
)
from virtual_insanity.desktop.fake_host import FakeHostDriver
from virtual_insanity.desktop.host_driver import HostActuator, HostDesktopDriver
from virtual_insanity.execution.autonomy import (
    ApprovalDecision,
    ApprovalState,
    AutonomyMode,
    stricter_mode,
)
from virtual_insanity.execution.base import LiveActuator
from virtual_insanity.execution.policy import ExecutionPolicy
from virtual_insanity.execution.tool_actuator import CombinedActuator, ToolActuator
from virtual_insanity.models.base import ModelProvider
from virtual_insanity.observability.local_sink import TraceSink
from virtual_insanity.sdk.telemetry import RunTelemetry
from virtual_insanity.workspace import Workspace

BROWSER_START_SECONDS = 30.0


@dataclass(frozen=True)
class SessionOptions:
    """What may vary between sessions of one operator configuration."""

    mode: AutonomyMode = AutonomyMode.DRY_RUN
    excluded_apps: tuple[str, ...] = ()
    excluded_domains: tuple[str, ...] = ()


class LiveSessionHandle:
    """Controls one session. Every method is safe to call from any thread."""

    def __init__(
        self,
        build: Callable[[Callable[[LiveEvent], None]], LiveSession],
        *,
        on_event: Callable[[LiveEvent], None] | None = None,
        read_telemetry: Callable[[str], RunTelemetry],
    ) -> None:
        self._changed = threading.Condition()
        self._turn = threading.Lock()
        self._pending = 0
        self._worker: threading.Thread | None = None
        self._error: BaseException | None = None
        self._closing = False
        self._listener = on_event
        self._read_telemetry = read_telemetry
        self._session = build(self._notify)
        # A forgotten handle must not leave a browser running when the program exits.
        atexit.register(self.close)

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self.close()

    # --- state -------------------------------------------------------------------------

    @property
    def session_id(self) -> str:
        """Also the run id for ``telemetry``, ``artifacts``, and ``read_artifact``."""

        return self._session.session_id

    @property
    def state(self) -> SessionState:
        return self._session.state

    @property
    def mode(self) -> AutonomyMode:
        """The mode in force, which may be stricter than the one requested."""

        return self._session.mode

    @property
    def done(self) -> bool:
        """Whether the session ended and its last event was recorded."""

        with self._changed:
            return self._finished()

    def result(self) -> LiveResult:
        """Current snapshot. Use ``wait`` to block first."""

        return self._session.result()

    def telemetry(self) -> RunTelemetry:
        """Privacy-safe summary from the local trace. Needs tracing enabled."""

        return self._read_telemetry(self.session_id)

    # --- events ------------------------------------------------------------------------

    def events_since(self, sequence: int) -> list[LiveEvent]:
        """Events after ``sequence``, without blocking."""

        return self._session.events[max(0, sequence) :]

    def events(self, *, after: int = 0) -> Iterator[LiveEvent]:
        """Yield events in order until the session ends.

        The iterator waits while the session is paused or needs approval, so answer from
        inside the loop or from another thread.
        """

        if self._worker is None and not self.done:
            raise VirtualInsanityError(
                "start the session before reading events", code="session_state_error"
            )
        sequence = after
        while True:
            with self._changed:
                while not (batch := self.events_since(sequence)) and not self._finished():
                    self._changed.wait()
                error = self._error
            if not batch:
                if error is not None:
                    raise error
                return
            for event in batch:
                sequence = event.sequence
                yield event

    def wait(self, timeout: float | None = None) -> LiveResult:
        """Block until the session ends, pauses, or needs approval, or ``timeout`` passes."""

        with self._changed:
            self._changed.wait_for(lambda: self._pending == 0, timeout)
            if self._error is not None:
                raise self._error
        return self.result()

    # --- operator controls -------------------------------------------------------------

    def start(self, objective: str) -> None:
        """Begin in the background. Browser start-up failures end the session as ``failed``."""

        if not objective.strip() or len(objective.strip()) > MAX_OBJECTIVE_LENGTH:
            raise MissionValidationError("objective is empty or too long")
        with self._changed:
            if self._worker is not None or self.state is not SessionState.IDLE:
                raise VirtualInsanityError("session already started", code="session_state_error")
            self._begin(lambda: self._session.run(objective))

    def submit_input(self, text: str) -> FastCommandName | None:
        """Operator input: a fast command that needs no model, otherwise guidance."""

        command = self._session.command(text)
        return None if command is None else command.name

    def steer(self, message: str) -> None:
        """Add guidance for the next model turn."""

        self._session.steer(message)

    def approve(self, approval_id: str) -> ApprovalState:
        """Accept the pending action. Returns ``expired`` when the answer came too late."""

        return self._answer(approval_id, ApprovalDecision.ACCEPT)

    def decline(self, approval_id: str) -> ApprovalState:
        """Refuse the pending action. The model is told and may try something else."""

        return self._answer(approval_id, ApprovalDecision.DECLINE)

    def pause(self) -> None:
        """Hold before the next step."""

        self._session.pause()

    def user_takeover(self) -> None:
        """Report that the user took the mouse or keyboard. Holds before the next action."""

        self._session.yield_to_user()

    def resume(self) -> None:
        """Continue after a pause or takeover."""

        with self._changed:
            if self.state is not SessionState.PAUSED:
                raise VirtualInsanityError(
                    f"session is {self.state.value}, not paused", code="session_state_error"
                )
            self._begin(self._resume)

    def cancel(self, reason: str = "operator") -> None:
        """Stop before the next action. An action already running finishes first.

        A model request is dropped at once, if the provider can do that.
        """

        self._session.cancel(reason)

    def register_escape_press(self) -> bool:
        """Cancel on the second press in quick succession. Returns whether it canceled."""

        return self._session.register_escape_press()

    def close(self, grace_seconds: float = 5.0) -> None:
        """Cancel if needed and release every resource. Safe to call more than once.

        A model or tool call still running after ``grace_seconds`` is abandoned.
        """

        atexit.unregister(self.close)
        self._closing = True
        self._session.cancel("closed")
        if threading.current_thread() is self._worker:
            return  # Called from an event listener; the session releases itself on return.
        with self._changed:
            self._changed.wait_for(lambda: self._pending == 0, grace_seconds)
        self._session.abort("closed")

    # --- internals ---------------------------------------------------------------------

    def _finished(self) -> bool:
        events = self._session.events
        ended = bool(events) and events[-1].type.value in TERMINAL_STATES
        return ended or (self._error is not None and self._pending == 0)

    def _answer(self, approval_id: str, decision: ApprovalDecision) -> ApprovalState:
        answer = self._session.answer_approval(approval_id, decision)
        with self._changed:
            self._begin(self._session.proceed)
        return answer

    def _resume(self) -> LiveResult:
        if self.state is not SessionState.PAUSED:
            return self.result()  # Two callers asked to resume the same pause.
        return self._session.resume()

    def _begin(self, step: Callable[[], LiveResult]) -> None:
        self._pending += 1
        self._worker = threading.Thread(
            target=self._work, args=(step,), name="vi-live-session", daemon=True
        )
        self._worker.start()

    def _work(self, step: Callable[[], LiveResult]) -> None:
        # An answer can arrive while the previous step is still returning; run them in turn.
        try:
            with self._turn:
                step()
        except BaseException as exc:
            # Raised to whoever waits. After close, a call that lost its browser is expected.
            if not self._closing:
                self._error = exc
        finally:
            with self._changed:
                self._pending -= 1
                self._changed.notify_all()
                if self._finished():
                    atexit.unregister(self.close)

    def _notify(self, event: LiveEvent) -> None:
        with self._changed:
            self._changed.notify_all()
        if self._listener is not None:
            self._listener(event)


SessionFactory = Callable[[SessionOptions], LiveSessionHandle]


# --- construction ----------------------------------------------------------------------


def live_policy(
    profile_policy: ExecutionPolicy,
    base_policy: ExecutionPolicy,
    *,
    host_driver: HostDesktopDriver | None,
    excluded_apps: Iterable[str],
    excluded_domains: Iterable[str],
) -> ExecutionPolicy:
    """Profile policy plus this session's exclusions, and host access only when authorized."""

    host = False
    if host_driver is not None:
        host = isinstance(host_driver, FakeHostDriver) or base_policy.allow_host_desktop
        if not host:
            raise AuthorizationError(
                "a real host driver needs allow_host_desktop: true in the policy",
                code="host_desktop_not_authorized",
            )
    try:
        return ExecutionPolicy.model_validate(
            {
                **profile_policy.model_dump(),
                "allow_host_desktop": host,
                "excluded_apps": [*profile_policy.excluded_apps, *excluded_apps],
                "excluded_domains": [*profile_policy.excluded_domains, *excluded_domains],
            }
        )
    except ValidationError as exc:
        fields = ", ".join(sorted({str(item["loc"][0]) for item in exc.errors()}))
        raise MissionValidationError(f"invalid live session option: {fields}") from exc


def resolve_attachment(
    attachment: BrowserAttachment | str,
    *,
    profile_dir: Path | str | None,
    cdp_url: str | None,
    headless: bool,
) -> BrowserAttachment:
    if isinstance(attachment, BrowserAttachment):
        if profile_dir is not None or cdp_url is not None:
            raise MissionValidationError("set profile_dir and cdp_url on the BrowserAttachment")
        return attachment
    try:
        return BrowserAttachment.model_validate(
            {
                "mode": attachment,
                "user_data_dir": None if profile_dir is None else Path(profile_dir),
                "cdp_endpoint": cdp_url,
                "headless": headless,
            }
        )
    except ValidationError as exc:
        reason = str(exc.errors()[0]["msg"]).removeprefix("Value error, ")
        reason = reason.replace("user_data_dir", "profile_dir").replace("cdp_endpoint", "cdp_url")
        raise MissionValidationError(f"invalid browser attachment: {reason}") from exc


def build_live_session(
    *,
    provider: ModelProvider,
    policy: ExecutionPolicy,
    mode: AutonomyMode,
    workspace: Workspace,
    workspace_write: bool,
    attachment: BrowserAttachment | None,
    fixture_root: str | None,
    host_driver: HostDesktopDriver | None,
    on_event: Callable[[LiveEvent], None],
    trace_sink: TraceSink | None,
    max_steps: int,
    timeout_seconds: float,
    max_tokens: int,
    approval_ttl_seconds: float,
    expect_screen: Iterable[ScreenCheck] = (),
) -> LiveSession:
    """Assemble a session. Nothing is launched until it runs."""

    mode = stricter_mode(policy.autonomy_mode, mode)
    if mode is not AutonomyMode.DRY_RUN and not policy.allow_non_dry_run:
        raise UnsupportedExecutionError(
            "the policy only allows dry_run", code="live_execution_blocked"
        )
    browser = None
    prepare = None
    if attachment is not None and fixture_root is not None:
        if not policy.allow_browser:
            raise UnsupportedExecutionError(
                "browser execution is not authorized by policy", code="browser_not_authorized"
            )
        root = str(validate_fixture_root(fixture_root))
        browser = started = BrowserSession(attachment)
        # A dry run must not open anything, least of all the operator's own browser.
        if mode is not AutonomyMode.DRY_RUN:

            def prepare() -> None:
                started.start(root, timeout_seconds=BROWSER_START_SECONDS)

    actuator: LiveActuator = ToolActuator(
        policy=policy, workspace=workspace, browser=browser, write_allowed=workspace_write
    )
    if host_driver is not None:
        actuator = CombinedActuator(actuator, HostActuator(host_driver, policy))
    browsing = browser is not None
    return LiveSession(
        provider=provider,
        actuator=actuator,
        policy=policy,
        mode=mode,
        on_event=on_event,
        trace_sink=trace_sink,
        # Same keys the agent graph reports, so prompts read them the same way.
        capabilities={
            "programmatic": True,
            "browser": browsing,
            "browser_runtime": browsing,
            "browser_enabled": browsing,
            "fixture_navigation": browsing,
            "public_internet": False,
            "research_enabled": False,
            "visual": False,
            "host_desktop": host_driver is not None,
        },
        max_steps=max_steps,
        timeout_seconds=timeout_seconds,
        max_tokens=max_tokens,
        approval_ttl_seconds=approval_ttl_seconds,
        session_id=workspace.mission_id,
        prepare=prepare,
        expect_screen=expect_screen,
    )


__all__ = [
    "LiveSessionHandle",
    "SessionFactory",
    "SessionOptions",
    "build_live_session",
    "live_policy",
    "resolve_attachment",
]
