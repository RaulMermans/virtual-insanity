"""Interruptible interactive session: a small LangGraph graph around one actuator.

The graph pauses with LangGraph ``interrupt`` for approval, pause, and user takeover, so a
resumed session continues at the paused step and never repeats a completed one. Checkpoints
stay in memory; a crashed process loses the session.

The model proposes an ending. The runtime decides it, and calls it verified only when checks
supplied by the trusted caller hold on a fresh view.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from collections import Counter, deque
from collections.abc import Callable, Iterable
from dataclasses import asdict, replace
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal, TypedDict, cast

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, interrupt
from pydantic import BaseModel, ConfigDict, Field

from virtual_insanity.core.context import pack_model_context
from virtual_insanity.core.contracts import (
    MAX_OBJECTIVE_LENGTH,
    RUN_ID_PATTERN,
    FinishDisposition,
)
from virtual_insanity.core.errors import (
    AuthorizationError,
    InvalidModelResponseError,
    MissionValidationError,
    ToolError,
    UnsupportedExecutionError,
    VirtualInsanityError,
)
from virtual_insanity.core.fast_path import FastCommand, FastCommandName, parse_fast_command
from virtual_insanity.execution.autonomy import (
    REDACTED,
    UNSOURCED,
    ActionDescriptor,
    ApprovalDecision,
    ApprovalGate,
    ApprovalState,
    AutonomyMode,
    Outcome,
    RiskLevel,
    decide,
    issue_permit,
    redact_text,
    redact_value,
    stricter_mode,
    value_words,
)
from virtual_insanity.execution.base import LiveActuator
from virtual_insanity.execution.policy import ExecutionPolicy
from virtual_insanity.models.base import ModelCompletion, ModelProvider, ModelRequest
from virtual_insanity.observability.events import EventType, TraceEvent
from virtual_insanity.observability.local_sink import TraceSink
from virtual_insanity.privacy import apply_external_telemetry_restrictions

MAX_INVALID_RESPONSES = 3
MAX_DECLINES = 2  # Of one action. After that the model is refused without asking.
MAX_DECLINED_REPEATS = 3  # Proposals after that limit. The last one ends the session.
MAX_STEER_CHARS = 2_000
MAX_PENDING_STEERS = 16
_NODES_PER_STEP = 5
_SHORT_ANSWER_WORDS = 4  # Longer text is a sentence, whose own words need no source.
_PLAIN_ANSWERS = frozenset({"yes", "no", "si", "true", "false", "none", "done", "unknown"})

LIVE_FINISH = (
    "End the session. Choose disposition by what CURRENT_PAGE shows now, not by what you tried. "
    "objective_completed: the objective asked for a state on screen, such as a pressed button or "
    "a filled field, and the page shows it, whether you caused it or it was already so. "
    "answer_produced: the objective only asked a question and answer holds the reply. "
    "execution_blocked: an action failed, had no effect, or was declined. "
    "capability_unavailable: the needed control or ability does not exist here, even if the "
    "objective says to stop in that case. "
    "insufficient_evidence: the page does not show whether it worked. "
    "In answer, say briefly what was done and what was not."
)
DECLINED = (
    "the operator declined this action. Do not propose it again, or another way to the same "
    "effect, unless the objective tells you to ask again. If the objective needs it, finish with "
    "execution_blocked"
)
NO_EFFECT = (
    "your last action changed nothing on screen, so it does not show success; check the current "
    "page, then act or finish with a disposition that matches it"
)
NO_ACTION = (
    "you took no action. objective_completed is right only if the page already shows the requested "
    "state. If the control the objective names is not on the page, it is capability_unavailable"
)
SUCCESS_LABELS = frozenset(
    {FinishDisposition.OBJECTIVE_COMPLETED.value, FinishDisposition.ANSWER_PRODUCED.value}
)


class SessionState(StrEnum):
    IDLE = "idle"
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    PAUSED = "paused"
    COMPLETED = "completed"
    CANCELED = "canceled"
    FAILED = "failed"


TERMINAL_STATES = frozenset({SessionState.COMPLETED, SessionState.CANCELED, SessionState.FAILED})


class LiveEventType(StrEnum):
    STATE_CHANGED = "state_changed"
    ACTION_PROPOSED = "action_proposed"
    APPROVAL_REQUIRED = "approval_required"
    OVERLAY_HINT = "overlay_hint"
    STEP_COMPLETED = "step_completed"
    CANCELED = "canceled"
    FAILED = "failed"
    COMPLETED = "completed"


class LiveEvent(BaseModel):
    """Operator-facing event. Sensitive arguments are already redacted."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    sequence: int
    type: LiveEventType
    session_id: str
    state: SessionState
    step: int
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    source: Literal["model", "operator"] | None = None
    tool_id: str | None = None
    arguments: dict[str, Any] | None = None
    target_label: str | None = None
    risk: RiskLevel | None = None
    outcome: Outcome | None = None
    ok: bool | None = None
    approval_id: str | None = None
    overlay: dict[str, Any] | None = None
    code: str | None = None
    reason: str | None = None
    answer: str | None = None


class ScreenCheck(BaseModel):
    """One fact the screen must show when the objective is met.

    Only the trusted caller supplies these. They are never sent to the model. They describe
    the end state, so side effects that must not happen need a check of their own.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    label: str = Field(min_length=1)
    value: str = Field(repr=False)
    role: str | None = None


class Intervention(BaseModel):
    """One time the runtime did not simply follow the model, and what came of it."""

    model_config = ConfigDict(extra="forbid")

    step: int
    kind: str
    reason: str
    proposed: str | None = None
    corrected: str | None = None
    # Filled in by the model's next turn, which the intervention caused.
    next_proposal: str | None = None
    next_ok: bool | None = None
    next_changed_screen: bool | None = None
    extra_ms: float | None = None
    extra_tokens: int | None = None


ObjectiveState = Literal["not_checked", "unknown", "satisfied", "not_satisfied"]


class LiveResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    session_id: str
    state: SessionState
    steps: int
    answer: str | None = None
    # Values in the answer that the session never saw: made up, or worked out by the model.
    unsourced: tuple[str, ...] = ()
    disposition: FinishDisposition | None = None
    # What the model claimed, before the runtime looked. ``disposition`` is the runtime's.
    proposed_disposition: FinishDisposition | None = None
    objective_state: ObjectiveState = "not_checked"
    # "verified" only when every ScreenCheck held on a fresh view and success was claimed.
    verification_status: Literal["unverified", "verified", "failed"] = "unverified"
    evidence: tuple[dict[str, Any], ...] = ()
    interventions: tuple[Intervention, ...] = ()
    error_code: str | None = None
    error_message: str | None = None
    approval_id: str | None = None
    hold_reason: str | None = None


class _GraphState(TypedDict, total=False):
    objective: str
    observations: list[dict[str, Any]]
    proposal: dict[str, Any] | None
    steps: int
    invalid: int
    challenged: bool
    unmet: bool
    tokens: int
    error_class: str | None
    error_detail: str | None
    fast_only: bool
    route: str
    answer: str | None
    disposition: str | None
    failure: list[str] | None


def _modality(tool_id: str | None) -> str:
    """Surface a tool acts on, as reported in telemetry."""

    for prefix, name in (("host_", "host_desktop"), ("browser_", "browser")):
        if tool_id is not None and tool_id.startswith(prefix):
            return name
    return "programmatic"


def _session_error(message: str) -> VirtualInsanityError:
    return VirtualInsanityError(message, code="session_state_error")


class LiveSession:
    """One interactive run. ``cancel``, ``steer``, and ``pause`` are safe from any thread."""

    def __init__(
        self,
        *,
        provider: ModelProvider,
        actuator: LiveActuator,
        policy: ExecutionPolicy,
        mode: AutonomyMode = AutonomyMode.ASK_RISKY,
        on_event: Callable[[LiveEvent], None] | None = None,
        trace_sink: TraceSink | None = None,
        capabilities: dict[str, Any] | None = None,
        max_steps: int = 16,
        timeout_seconds: float = 300.0,
        max_tokens: int = 100_000,
        escape_window_seconds: float = 0.6,
        approval_ttl_seconds: float = 300.0,
        clock: Callable[[], float] = time.monotonic,
        session_id: str | None = None,
        prepare: Callable[[], None] | None = None,
        expect_screen: Iterable[ScreenCheck] = (),
    ) -> None:
        """``prepare`` acquires slow resources, such as a browser, once ``run`` is called.

        ``expect_screen`` lets the runtime verify completion itself. Without it every result
        stays unverified.
        """

        apply_external_telemetry_restrictions()
        if max_steps < 1 or timeout_seconds <= 0 or escape_window_seconds <= 0:
            raise MissionValidationError("live session limits must be positive")
        self.session_id = session_id or str(uuid.uuid4())
        if not RUN_ID_PATTERN.fullmatch(self.session_id):
            raise MissionValidationError("invalid session id")
        # A caller can narrow the policy's mode, never widen it.
        self.mode = stricter_mode(policy.autonomy_mode, mode)
        self.events: list[LiveEvent] = []
        self._provider = provider
        self._actuator = actuator
        self._policy = policy
        self._on_event = on_event
        self._sink = trace_sink
        self._capabilities = dict(capabilities or {})
        self._max_steps = max_steps
        self._timeout = timeout_seconds
        self._max_tokens = max_tokens
        self._escape_window = escape_window_seconds
        self._clock = clock
        self._gate = ApprovalGate(ttl_seconds=approval_ttl_seconds, clock=clock)
        self._lock = threading.RLock()
        self._cancel = threading.Event()
        self._cancel_reason = "operator"
        self._pause = threading.Event()
        self._yielded = threading.Event()
        self._prepare = prepare
        self._steers: deque[str] = deque()
        self._fast: deque[tuple[str, dict[str, Any]]] = deque()
        self._last_escape: float | None = None
        self._state = SessionState.IDLE
        self._active = False
        self._torn_down = False
        self._ended = False
        self._used_seconds = 0.0
        self._segment_started: float | None = None
        self._step = 0
        self._action: ActionDescriptor | None = None
        self._approval_id: str | None = None
        self._approval_state: ApprovalState | None = None
        self._declined: Counter[str] = Counter()  # How often each action was declined.
        self._shown: set[str] = set()  # Text the model saw on screen, as padded value words.
        self._invented: set[str] = set()  # Text it typed without a source. Never a source later.
        self._sizes: set[str] = set()  # Screen sizes the model was told: for answers, not typing.
        self._unsourced: tuple[str, ...] = ()  # Values of the final answer without a source.
        self._expect_screen = tuple(expect_screen)
        self._interventions: list[Intervention] = []
        self._awaiting_next = False  # The newest intervention still waits for its outcome.
        self._proposed_disposition: str | None = None
        self._objective_state: ObjectiveState = "not_checked"
        self._evidence: tuple[dict[str, Any], ...] = ()
        self._asking: int | None = None  # The thread that waits for the model, if any.
        self._acted = False  # Something more than looking or navigating was done.
        self._no_effect = False  # The last action was safe to repeat and changed nothing.
        self._hold_reason: str | None = None
        self._result: LiveResult | None = None
        self._graph = self._compile()

    # --- operator controls -------------------------------------------------------------

    @property
    def state(self) -> SessionState:
        return self._state

    def run(self, objective: str) -> LiveResult:
        """Start the session. Returns when it ends, pauses, or needs approval."""

        text = objective.strip()
        if not text or len(text) > MAX_OBJECTIVE_LENGTH:
            raise MissionValidationError("objective is empty or too long")
        if not self._open():
            return self.result()
        command = parse_fast_command(text, allowed_origins=self._actuator.origins())
        if command is not None and command.name is FastCommandName.CANCEL:
            self.cancel()
            return self.result()
        fast_only = False
        if command is not None and command.name is FastCommandName.PAUSE:
            self._finish(
                SessionState.FAILED, code="session_state_error", message="nothing is running yet"
            )
            return self.result()
        if command is not None:
            fast_only = self._queue_fast(command)
        return self._drive({"objective": text, "fast_only": fast_only})

    def _open(self) -> bool:
        """Acquire resources. Returns whether the session may continue."""

        with self._lock:
            if self._active or self._state is not SessionState.IDLE:
                raise _session_error(f"session is {self._state.value}, not idle")
            self._active = True
        try:
            self._trace_event(EventType.MISSION_STARTED, status="started", decision=self.mode.value)
            if self._prepare is not None and not self._cancel.is_set():
                self._prepare()
        except VirtualInsanityError as exc:
            if not self._cancel.is_set():
                self._finish(SessionState.FAILED, code=exc.code, message=str(exc))
        except BaseException as exc:
            self._finish(SessionState.FAILED, code="classified_error", message=type(exc).__name__)
            raise
        finally:
            with self._lock:
                self._active = False
        if self._cancel.is_set():
            self._finish(SessionState.CANCELED)
        return self._state not in TERMINAL_STATES

    def resume(self) -> LiveResult:
        """Continue after a pause or a user takeover."""

        with self._lock:
            if self._active or self._state is not SessionState.PAUSED:
                raise _session_error(f"session is {self._state.value}, not paused")
            self._pause.clear()
            self._yielded.clear()
        return self._drive(Command(resume="resume"))

    def answer_approval(self, approval_id: str, decision: ApprovalDecision) -> ApprovalState:
        """Record the operator's answer without continuing. Follow with ``proceed``."""

        with self._lock:
            if self._active or self._state is not SessionState.AWAITING_APPROVAL:
                raise _session_error(f"session is {self._state.value}, not awaiting approval")
            answer = self._gate.resolve(approval_id, decision)
            self._approval_state = answer
            self._approval_id = None
        self._trace_event(
            EventType.AUTH_DECISION, status="approval_resolved", decision=answer.value, step=True
        )
        if answer is ApprovalState.CANCELED:
            self.cancel("approval_canceled")
        return answer

    def proceed(self) -> LiveResult:
        """Continue after ``answer_approval``."""

        if self._state in TERMINAL_STATES:
            return self.result()
        if self._state is not SessionState.AWAITING_APPROVAL or self._approval_state is None:
            raise _session_error("the approval has not been answered")
        return self._drive(Command(resume="resolved"))

    def resolve_approval(self, approval_id: str, decision: ApprovalDecision) -> LiveResult:
        """Answer the pending approval. Only the operator's interface may call this."""

        self.answer_approval(approval_id, decision)
        return self.proceed()

    def cancel(self, reason: str = "operator") -> None:
        """Stop before the next action. An action already in flight finishes first.

        A model request is dropped at once, if the provider can do that.
        """

        with self._lock:
            if self._state in TERMINAL_STATES:
                return
            if not self._cancel.is_set():
                self._cancel_reason = reason
                self._cancel.set()
            waiting = self._asking
            if self._active and waiting is None:
                return
        if waiting is not None:
            stop = getattr(self._provider, "stop_request", None)
            if stop is not None:
                stop(waiting)
            return
        self._finish(SessionState.CANCELED)

    def abort(self, reason: str = "operator") -> None:
        """Cancel and release resources now, even while a model or tool call is running.

        The call's own thread finishes later and its outcome is discarded.
        """

        self.cancel(reason)
        self._finish(SessionState.CANCELED)

    def yield_to_user(self) -> None:
        """The operator's interface saw the user take over. Hold before the next action."""

        self._yielded.set()

    def pause(self) -> None:
        """Hold before the next step."""

        self._pause.set()

    def register_escape_press(self) -> bool:
        """Cancel on the second press inside the window. Returns whether it canceled."""

        now = self._clock()
        with self._lock:
            previous, self._last_escape = self._last_escape, now
            doubled = previous is not None and now - previous <= self._escape_window
            if doubled:
                self._last_escape = None
        if doubled:
            self.cancel("double_escape")
        return doubled

    def steer(self, message: str) -> None:
        """Queue guidance for the next model call. Earlier context is kept."""

        text = message.strip()
        if not text or len(text) > MAX_STEER_CHARS:
            raise MissionValidationError("steering message is empty or too long")
        with self._lock:
            if self._state in TERMINAL_STATES:
                raise _session_error(f"session is {self._state.value}")
            if len(self._steers) >= MAX_PENDING_STEERS:
                raise _session_error("too many pending steering messages")
            self._steers.append(text)

    def command(self, text: str) -> FastCommand | None:
        """Handle operator input mid-session: a fast command, otherwise steering."""

        if self._state in TERMINAL_STATES:
            raise _session_error(f"session is {self._state.value}")
        command = parse_fast_command(text, allowed_origins=self._actuator.origins())
        if command is not None:
            if command.name is FastCommandName.CANCEL:
                self.cancel()
                return command
            if command.name is FastCommandName.PAUSE:
                self.pause()
                return command
            if self._queue_fast(command):
                return command
        self.steer(text)
        return None

    def result(self) -> LiveResult:
        if self._result is not None:
            return self._result
        return LiveResult(
            session_id=self.session_id,
            state=self._state,
            steps=self._step,
            approval_id=self._approval_id,
            hold_reason=self._hold_reason,
        )

    # --- driving the graph -------------------------------------------------------------

    def _queue_fast(self, command: FastCommand) -> bool:
        action = self._actuator.fast_action(command.name.value, command.argument)
        if action is None:
            return False
        with self._lock:
            if len(self._fast) >= MAX_PENDING_STEERS:
                raise _session_error("too many pending commands")
            self._fast.append(action)
        return True

    def _drive(self, graph_input: Any) -> LiveResult:
        with self._lock:
            if self._active or self._state in TERMINAL_STATES:
                raise _session_error("session is already running or finished")
            self._active = True
            self._segment_started = self._clock()
        config: RunnableConfig = {
            "configurable": {"thread_id": self.session_id},
            "recursion_limit": self._max_steps * _NODES_PER_STEP + 10,
        }
        try:
            self._hold_reason = None
            self._set_state(SessionState.RUNNING)
            output = cast(dict[str, Any], self._graph.invoke(graph_input, config))
            held = bool(output.get("__interrupt__"))
            with self._lock:
                self._end_segment()
                canceled = self._cancel.is_set()
            if canceled:
                self._finish(SessionState.CANCELED)
            elif held:
                self._hold()
            elif output.get("failure"):
                code, message = output["failure"]
                self._finish(SessionState.FAILED, code=code, message=message)
            else:
                self._finish(
                    SessionState.COMPLETED,
                    answer=output.get("answer"),
                    disposition=output.get("disposition"),
                )
        except VirtualInsanityError as exc:
            self._finish(SessionState.FAILED, code=exc.code, message=str(exc))
        except BaseException as exc:
            # Unknown failures are recorded, then raised rather than hidden.
            self._finish(SessionState.FAILED, code="classified_error", message=type(exc).__name__)
            raise
        finally:
            with self._lock:
                self._end_segment()
            if self._state in TERMINAL_STATES:
                self._teardown()
        return self.result()

    def _end_segment(self) -> None:
        if self._segment_started is not None:
            self._used_seconds += self._clock() - self._segment_started
            self._segment_started = None
        self._active = False

    def _hold(self) -> None:
        # Emitted after the graph has returned, so a listener may answer immediately.
        if self._hold_reason is not None:
            self._set_state(SessionState.PAUSED, reason=self._hold_reason)
            return
        action, approval_id = self._action, self._approval_id
        if action is None or not self._set_state(SessionState.AWAITING_APPROVAL):
            return
        self._emit(
            LiveEventType.APPROVAL_REQUIRED,
            approval_id=approval_id,
            outcome=Outcome.REQUIRE_APPROVAL,
            reason=action.reason,
            **self._action_fields(action),
        )

    def _finish(
        self,
        state: SessionState,
        *,
        code: str | None = None,
        message: str | None = None,
        answer: str | None = None,
        disposition: str | None = None,
    ) -> None:
        with self._lock:
            if self._state in TERMINAL_STATES:
                return
            self._state = state
            self._active = False
            self._hold_reason = None
            self._approval_id = None
            reason = self._cancel_reason if state is SessionState.CANCELED else message
            if self._unsourced and state is SessionState.COMPLETED:
                reason = f"no source for: {', '.join(self._unsourced)}"
            self._result = LiveResult(
                session_id=self.session_id,
                state=state,
                steps=self._step,
                answer=answer,
                unsourced=self._unsourced,
                disposition=None if disposition is None else FinishDisposition(disposition),
                proposed_disposition=None
                if self._proposed_disposition is None
                else FinishDisposition(self._proposed_disposition),
                objective_state=self._objective_state,
                verification_status=self._verification(state, disposition),
                evidence=self._evidence,
                interventions=tuple(self._interventions),
                error_code=code,
                error_message=None if message is None else redact_text(message),
                hold_reason=self._cancel_reason if state is SessionState.CANCELED else None,
            )
        try:
            self._emit(LiveEventType.STATE_CHANGED, reason=reason)
            self._emit(LiveEventType(state.value), code=code, reason=reason, answer=answer)
        finally:
            self._teardown()

    def _verification(
        self, state: SessionState, disposition: str | None
    ) -> Literal["unverified", "verified", "failed"]:
        if state is not SessionState.COMPLETED:
            return "unverified"
        if self._objective_state == "not_satisfied":
            return "failed"
        met = self._objective_state == "satisfied"
        done = disposition == FinishDisposition.OBJECTIVE_COMPLETED.value
        return "verified" if met and done else "unverified"

    def _teardown(self) -> None:
        """Release the actuator exactly once, whatever ended the session."""

        with self._lock:
            if self._torn_down:
                return
            self._torn_down = True
        self._steers.clear()
        self._fast.clear()
        self._action = None
        self._actuator.close()

    # --- events ------------------------------------------------------------------------

    def _set_state(self, state: SessionState, *, reason: str | None = None) -> bool:
        """Move to a non-terminal state unless another thread already ended the session."""

        with self._lock:
            if self._state in TERMINAL_STATES:
                return False
            self._state = state
        self._emit(LiveEventType.STATE_CHANGED, reason=reason)
        return True

    def _action_fields(self, action: ActionDescriptor) -> dict[str, Any]:
        label = None if action.target is None else redact_text(action.target.label)[:120]
        return {
            "tool_id": action.tool_id,
            "arguments": action.public_arguments(self._policy),
            "target_label": label,
            "risk": action.risk,
        }

    def _emit(self, event_type: LiveEventType, **fields: Any) -> None:
        if fields.get("reason") is not None:
            fields["reason"] = redact_text(str(fields["reason"]))
        with self._lock:
            if self._ended:
                return  # An aborted call may still report; nothing follows the final event.
            self._ended = event_type.value in TERMINAL_STATES
            event = LiveEvent(
                sequence=len(self.events) + 1,
                type=event_type,
                session_id=self.session_id,
                state=self._state,
                step=self._step,
                **fields,
            )
            self.events.append(event)
        self._trace(event)
        if self._on_event is not None:
            self._on_event(event)

    def _trace(self, event: LiveEvent) -> None:
        """Mirror to the local trace without arguments, labels, or answers."""

        kinds = {
            LiveEventType.STATE_CHANGED: EventType.SESSION_STATE,
            LiveEventType.ACTION_PROPOSED: EventType.AUTH_DECISION,
            LiveEventType.APPROVAL_REQUIRED: EventType.AUTH_DECISION,
            LiveEventType.OVERLAY_HINT: EventType.SESSION_HINT,
            LiveEventType.STEP_COMPLETED: (
                EventType.TOOL_COMPLETED if event.ok else EventType.TOOL_FAILED
            ),
            LiveEventType.CANCELED: EventType.OPERATION_CANCELLED,
            LiveEventType.FAILED: EventType.MISSION_FAILED,
            LiveEventType.COMPLETED: EventType.MISSION_COMPLETED,
        }
        changed = event.type is LiveEventType.STATE_CHANGED
        ran = event.type is LiveEventType.STEP_COMPLETED
        self._trace_event(
            kinds[event.type],
            status=event.state.value if changed else event.type.value,
            step=event.tool_id is not None,
            tool_id=event.tool_id,
            modality=_modality(event.tool_id) if ran else None,
            decision=None if event.outcome is None else event.outcome.value,
            error_class=event.code,
        )

    def _trace_event(
        self, kind: EventType, *, status: str, step: bool = False, **fields: Any
    ) -> None:
        if self._sink is None:
            return
        action_id = f"act-{self._step:04d}" if step else None
        self._sink.emit(
            TraceEvent(
                run_id=self.session_id,
                event_type=kind,
                status=status,
                action_id=action_id,
                **fields,
            )
        )

    # --- interventions and completion --------------------------------------------------

    def _intervene(
        self, kind: str, reason: str, *, proposed: str | None = None, corrected: str | None = None
    ) -> None:
        self._interventions.append(
            Intervention(
                step=self._step, kind=kind, reason=reason, proposed=proposed, corrected=corrected
            )
        )
        self._awaiting_next = True
        self._trace_event(EventType.RUNTIME_INTERVENTION, status=kind, step=True)

    def _note_reply(self, completion: ModelCompletion | None, elapsed_ms: float) -> None:
        """Charge the turn that followed an intervention to it."""

        if not self._awaiting_next:
            return
        last = self._interventions[-1]
        last.extra_ms = round(elapsed_ms, 1)
        if completion is None:
            last.next_proposal, last.next_ok = "unusable reply", False
            self._awaiting_next = False
            return
        if completion.usage_known:
            last.extra_tokens = (completion.prompt_tokens or 0) + (
                completion.completion_tokens or 0
            )
        if completion.kind == "tool":
            last.next_proposal = (completion.tool_id or "")[:64]
        else:
            last.next_proposal = f"finish:{completion.disposition}"[:64]
            self._awaiting_next = False

    def _note_outcome(self, *, ok: bool, changed: bool | None = None) -> None:
        if self._awaiting_next and self._interventions[-1].next_proposal is not None:
            last = self._interventions[-1]
            last.next_ok, last.next_changed_screen = ok, changed
            self._awaiting_next = False

    def _check_screen(self) -> ObjectiveState:
        """Compare a fresh view with the caller's checks. The model has no part in this."""

        if not self._expect_screen:
            return "not_checked"
        view = self._actuator.view() or {}
        nodes = view.get("nodes")
        evidence: list[dict[str, Any]] = []
        for check in self._expect_screen:
            found = [
                node
                for node in (nodes if isinstance(nodes, list) else [])
                if node.get("label") == check.label
                and (check.role is None or node.get("role") == check.role)
            ]
            shown = found[0].get("value") if len(found) == 1 else None
            if nodes is None or shown == REDACTED or len(found) > 1:
                met: bool | None = None  # Hidden, redacted, or ambiguous: nothing is proven.
            elif not found:
                met = None if view.get("truncated") else False
            else:
                met = (shown or "") == check.value
            evidence.append({"label": check.label, "role": check.role, "met": met})
        self._evidence = tuple(evidence)
        results = {item["met"] for item in evidence}
        if False in results:
            return "not_satisfied"
        return "unknown" if None in results else "satisfied"

    def _conclude(
        self, state: _GraphState, update: _GraphState, completion: ModelCompletion
    ) -> _GraphState:
        """Turn the model's proposed ending into the runtime's."""

        proposed = str(completion.disposition)
        self._proposed_disposition = proposed
        self._objective_state = self._check_screen()
        if self._cancel.is_set():
            return {**update, "route": "end"}
        final = proposed
        # A refusal stays a refusal, whatever the screen shows.
        met = self._objective_state == "satisfied"
        unmet = self._objective_state == "not_satisfied"
        if proposed in SUCCESS_LABELS and (met or (self._acted and not unmet)):
            # Both success labels often fit, and then chance decides which one a model writes.
            final = FinishDisposition.OBJECTIVE_COMPLETED.value
            if final != proposed:
                self._intervene(
                    "label_corrected",
                    "every check of the caller holds"
                    if met
                    else "something was done, so the objective was not only a question",
                    proposed=proposed,
                    corrected=final,
                )
        elif proposed in SUCCESS_LABELS and unmet:
            if not state.get("unmet"):
                self._intervene("objective_not_met", "a check does not hold", proposed=proposed)
                return {
                    **update,
                    "unmet": True,
                    "error_class": "objective_not_met",
                    "error_detail": "the runtime checked the screen and the objective is not met; "
                    "do not repeat an action that already ran unless the page calls for it; "
                    "continue, or finish with execution_blocked and say what is missing",
                    "route": "checkpoint",
                }
            final = FinishDisposition.INSUFFICIENT_EVIDENCE.value
            self._intervene(
                "claim_rejected",
                "a check still does not hold",
                proposed=proposed,
                corrected=final,
            )
        self._unsourced = self._without_source(completion, state)
        return {**update, "answer": completion.answer, "disposition": final, "route": "end"}

    @staticmethod
    def _approval_key(action: ActionDescriptor) -> str:
        """Identifies what is being asked, so aiming at the same target another way counts too."""

        if action.target is None or not action.target.label:
            return action.digest
        aim = {"node_id", "x", "y", "ref"}
        if action.has_source is False:
            aim.add("text")  # Another made-up value for the same field is the same question.
        rest = {key: value for key, value in action.arguments.items() if key not in aim}
        return json.dumps(
            [action.tool_id, asdict(action.target), rest],
            sort_keys=True,
            default=str,
        )

    # --- graph nodes -------------------------------------------------------------------

    def _compile(self) -> CompiledStateGraph[_GraphState]:
        graph: StateGraph[_GraphState] = StateGraph(_GraphState)
        graph.add_node("checkpoint", self._checkpoint)
        graph.add_node("propose", self._propose)
        graph.add_node("gate", self._review)
        graph.add_node("await_approval", self._await_approval)
        graph.add_node("execute", self._execute)
        graph.add_edge(START, "checkpoint")
        for name in ("checkpoint", "propose", "gate", "await_approval", "execute"):
            graph.add_conditional_edges(
                name,
                lambda state: str(state.get("route") or "end"),
                {
                    "checkpoint": "checkpoint",
                    "propose": "propose",
                    "gate": "gate",
                    "await_approval": "await_approval",
                    "execute": "execute",
                    "end": END,
                },
            )
        return graph.compile(checkpointer=InMemorySaver())

    def _remaining_seconds(self) -> float:
        """Time left, counting only time spent running, not waiting for the operator."""

        started = self._segment_started
        current = 0.0 if started is None else self._clock() - started
        return self._timeout - self._used_seconds - current

    def _wanted_hold(self) -> str | None:
        if self._yielded.is_set() or self._actuator.user_took_over():
            return "user_takeover"
        return "paused" if self._pause.is_set() else None

    def _checkpoint(self, state: _GraphState) -> _GraphState:
        """Between steps: honor cancel, takeover, pause, and budgets."""

        while not self._cancel.is_set() and (reason := self._wanted_hold()) is not None:
            self._hold_reason = reason
            interrupt(reason)
            self._hold_reason = None
        if self._cancel.is_set():
            return {"route": "end"}
        steps = int(state.get("steps") or 0)
        if state.get("fast_only") and steps and not self._fast and not self._steers:
            last = (state.get("observations") or [{}])[-1]
            if last.get("ok") is False:
                failure = [str(last.get("error_class")), str(last.get("error"))]
                return {"route": "end", "failure": failure}
            return {"route": "end"}
        if steps >= self._max_steps:
            return {"route": "end", "failure": ["budget_exceeded", "step budget exhausted"]}
        if self._remaining_seconds() <= 0:
            return {"route": "end", "failure": ["budget_exceeded", "session time exhausted"]}
        if int(state.get("tokens") or 0) > self._max_tokens:
            return {"route": "end", "failure": ["budget_exceeded", "token budget exhausted"]}
        return {"route": "propose"}

    def _propose(self, state: _GraphState) -> _GraphState:
        steps = int(state.get("steps") or 0) + 1
        self._step = steps
        with self._lock:
            fast = self._fast.popleft() if self._fast else None
            steers = [] if fast is not None else list(self._steers)
            if fast is None:
                self._steers.clear()
        if steers:
            self._declined.clear()  # New guidance may make a declined action wanted.
        if fast is not None:
            tool_id, arguments = fast
            proposal = {"tool_id": tool_id, "arguments": arguments, "source": "operator"}
            return {"steps": steps, "proposal": proposal, "route": "gate"}
        objective = "\n\n".join(
            [str(state["objective"]), *(f"Operator update: {item}" for item in steers)]
        )
        update: _GraphState = {"steps": steps, "objective": objective, "fast_only": False}
        packed = pack_model_context(list(state.get("observations") or []))
        page = self._redact(self._actuator.view()) or packed.current_page or {}
        self._remember_screen(page)
        cards = self._actuator.tools()
        used = int(state.get("tokens") or 0)
        remaining_tokens = max(1, self._max_tokens - used)
        request = ModelRequest(
            run_id=self.session_id,
            objective=objective,
            timeout_seconds=max(0.1, self._remaining_seconds()),
            tool_ids=[str(card["tool_id"]) for card in cards],
            tools=cards,
            observations=packed.observations,
            last_error_class=state.get("error_class")
            or ("no_observed_effect" if self._no_effect else None),
            last_error_detail=state.get("error_detail") or (NO_EFFECT if self._no_effect else None),
            max_output_tokens=min(1024, remaining_tokens),
            remaining_tokens=remaining_tokens,
            remaining_steps=self._max_steps - steps + 1,
            remaining_tool_calls=self._max_steps - steps + 1,
            capabilities=self._capabilities,
            current_page=page or None,
            retained_facts=packed.facts,
            finish_description=LIVE_FINISH,
            # A repeated question gets the same unreadable reply at temperature 0.
            prompt_role="repair" if state.get("invalid") else "act",
            # With nothing left to do, models tend to report in prose. Only an action is accepted.
            structured=True,
        )
        completion = self._ask(request)
        if completion is None:
            return self._unusable_reply(state, update)
        if completion.usage_known:
            used += (completion.prompt_tokens or 0) + (completion.completion_tokens or 0)
            update["tokens"] = used
            self._trace_event(
                EventType.BUDGET,
                status="consumed",
                budget_name="tokens",
                budget_used=used,
                budget_limit=self._max_tokens,
                budget_usage_known=True,
            )
        if self._cancel.is_set():
            return {**update, "route": "end"}
        if completion.kind == "tool" and completion.tool_id:
            proposal = {
                "tool_id": completion.tool_id,
                "arguments": dict(completion.arguments),
                "source": "model",
            }
            return {**update, "proposal": proposal, "invalid": 0, "route": "gate"}
        dispositions = {item.value for item in FinishDisposition}
        if completion.kind == "finish" and completion.disposition in dispositions:
            if self._steers or self._fast:
                # Guidance that arrived during this call must not be lost to a finish.
                return {**update, "route": "checkpoint"}
            claims = completion.disposition == FinishDisposition.OBJECTIVE_COMPLETED.value or (
                self._acted and completion.disposition in SUCCESS_LABELS
            )
            if (
                claims
                and not state.get("challenged")
                and (self._no_effect or self._nothing_attempted(state))
            ):
                self._intervene(
                    "completion_challenged",
                    "the last action changed nothing on screen"
                    if self._no_effect
                    else "nothing was done",
                    proposed=completion.disposition,
                )
                return {
                    **update,
                    "challenged": True,
                    "error_class": "no_observed_effect",
                    "error_detail": NO_EFFECT if self._no_effect else NO_ACTION,
                    "route": "checkpoint",
                }
            return self._conclude(state, update, completion)
        return self._unusable_reply(state, update)

    def _unusable_reply(self, state: _GraphState, update: _GraphState) -> _GraphState:
        """Say what was wrong and ask again, a bounded number of times in a row."""

        if self._cancel.is_set():
            return {**update, "route": "end"}
        invalid = int(state.get("invalid") or 0) + 1
        if invalid >= MAX_INVALID_RESPONSES:
            failure = ["invalid_model_response", "model returned no usable action"]
            return {**update, "route": "end", "failure": failure}
        self._intervene("unusable_reply_retried", "no usable action in the reply")
        detail = "return one listed tool call, or finish with a disposition"
        if self._no_effect:
            detail += "; your last action already ran and changed nothing on screen"
        return {
            **update,
            "invalid": invalid,
            "error_class": "invalid_model_response",
            "error_detail": detail,
            "route": "checkpoint",
        }

    def _ask(self, request: ModelRequest) -> ModelCompletion | None:
        """The model's reply, or None if the provider could not read an action in it."""

        started = self._clock()
        self._asking = threading.get_ident()
        try:
            completion = self._provider.complete(request)
        except VirtualInsanityError as exc:
            if self._cancel.is_set():
                return None  # The request was dropped on purpose; its error means nothing.
            self._trace_event(EventType.MODEL_FAILED, status="failed", error_class=exc.code)
            if isinstance(exc, InvalidModelResponseError):
                self._note_reply(None, (self._clock() - started) * 1000)
                return None
            raise
        finally:
            self._asking = None
        self._trace_event(
            EventType.MODEL_COMPLETED,
            status="completed",
            provider=completion.provider,
            model_id=completion.model_id,
            duration_ms=max(0.0, (self._clock() - started) * 1000),
        )
        self._note_reply(completion, (self._clock() - started) * 1000)
        return completion

    def _review(self, state: _GraphState) -> _GraphState:
        """Validate, classify, and decide the proposal."""

        proposal = state.get("proposal") or {}
        tool_id = str(proposal.get("tool_id") or "")
        source = proposal.get("source")
        try:
            action = self._trace_value(
                self._actuator.describe(tool_id, dict(proposal.get("arguments") or {})), state
            )
        except (ToolError, AuthorizationError, UnsupportedExecutionError) as exc:
            self._emit(
                LiveEventType.ACTION_PROPOSED,
                source=source,
                tool_id=tool_id[:64],
                outcome=Outcome.BLOCK,
                code=exc.code,
                reason=str(exc),
            )
            return self._refused(state, tool_id, {}, exc.code, str(exc))
        self._action = action
        decision = decide(action, self._policy, self.mode)
        self._emit(
            LiveEventType.ACTION_PROPOSED,
            source=source,
            outcome=decision.outcome,
            code=decision.code,
            reason=decision.reason,
            **self._action_fields(action),
        )
        if decision.outcome is Outcome.EXECUTE:
            return {"route": "execute"}
        if decision.outcome is Outcome.REQUIRE_APPROVAL:
            key = self._approval_key(action)
            if source == "model" and self._declined[key] >= MAX_DECLINES:
                self._note_outcome(ok=False)
                self._declined[key] += 1
                last = self._declined[key] >= MAX_DECLINES + MAX_DECLINED_REPEATS
                self._intervene(
                    "ended_on_declined_repeat" if last else "declined_repeat_refused",
                    f"declined {MAX_DECLINES} times",
                    proposed=tool_id,
                )
                if last:
                    failure = ["approval_declined", "the model kept proposing a declined action"]
                    return {"route": "end", "failure": failure}
                return self._refused(
                    state,
                    tool_id,
                    action.public_arguments(self._policy),
                    "approval_declined",
                    "the operator keeps declining this action and will not be asked again; "
                    "finish with execution_blocked and say what was not done",
                )
            self._approval_state = None
            self._approval_id = self._gate.request(action).approval_id
            return {"route": "await_approval"}
        arguments = action.public_arguments(self._policy)
        if decision.outcome is Outcome.BLOCK:
            code = decision.code or "autonomy_restricted"
            return self._refused(state, tool_id, arguments, code, decision.reason)
        output: dict[str, Any] = {"executed": False, "note": decision.reason}
        if decision.outcome is Outcome.SUGGEST:
            overlay = self._redact(self._actuator.show_hint(action))
            self._emit(LiveEventType.OVERLAY_HINT, overlay=overlay, **self._action_fields(action))
        return self._observed(state, tool_id, arguments, output)

    def _await_approval(self, state: _GraphState) -> _GraphState:
        # Only the interrupt lives here: LangGraph re-runs this node when it resumes.
        if self._approval_state is None:
            interrupt("approval")
        action = self._action
        assert action is not None
        if self._approval_state is ApprovalState.ACCEPTED:
            return {"route": "execute"}
        expired = self._approval_state is ApprovalState.EXPIRED
        if not expired:
            self._declined[self._approval_key(action)] += 1
        return self._refused(
            state,
            action.tool_id,
            action.public_arguments(self._policy),
            "approval_declined",
            "the approval expired" if expired else DECLINED,
        )

    def _execute(self, state: _GraphState) -> _GraphState:
        if self._cancel.is_set():
            return {"route": "end"}
        if self._wanted_hold() is not None:
            # The screen may change while the user is in control, so propose again after.
            return {"route": "checkpoint"}
        reviewed = self._action
        assert reviewed is not None
        tool_id, arguments = reviewed.tool_id, reviewed.public_arguments(self._policy)
        try:
            # Resolve the target again: it may have changed since review or approval.
            action = self._trace_value(self._actuator.describe(tool_id, reviewed.arguments), state)
            approved = self._gate.consume(action)
            if action.digest != reviewed.digest:
                raise ToolError("the target changed before the action ran", code="stale_element")
            permit = issue_permit(action, self._policy, self.mode, approved=approved)
            if action.has_source is False:
                # Noted first: a failed attempt may still have typed it.
                self._invented.add(f" {value_words(str(action.arguments['text']))} ")
            output = self._actuator.perform(action, permit)
        except (ToolError, AuthorizationError, UnsupportedExecutionError) as exc:
            self._emit(
                LiveEventType.STEP_COMPLETED,
                tool_id=tool_id,
                risk=reviewed.risk,
                ok=False,
                code=exc.code,
                reason=str(exc),
            )
            return self._refused(state, tool_id, arguments, exc.code, str(exc))
        self._emit(LiveEventType.STEP_COMPLETED, tool_id=tool_id, risk=action.risk, ok=True)
        self._note_outcome(ok=True, changed=output.get("changed"))
        self._acted = self._acted or (action.mutates and action.risk is not RiskLevel.READ)
        if output.get("performed"):
            # Risky actions are left out: a challenge could make the model send something twice.
            repeatable = action.risk in {RiskLevel.READ, RiskLevel.REVERSIBLE}
            self._no_effect = repeatable and output.get("changed") is False
        return self._observed(state, tool_id, arguments, output)

    def _nothing_attempted(self, state: _GraphState) -> bool:
        """Refused and failed actions count as attempts: one may have gone through.

        Left out: modes that never act, and sessions whose own screen check decides.
        """
        if self.mode in {AutonomyMode.DRY_RUN, AutonomyMode.GUIDE} or self._expect_screen:
            return False
        seen = [str(item.get("tool_id")) for item in state.get("observations") or []]
        return all(tool_id.endswith(("_observe", "_wait")) for tool_id in seen)

    # --- where a typed value comes from ------------------------------------------------

    def _remember_screen(self, page: dict[str, Any]) -> None:
        # shortcut: results of other tools are not sources, so text read from a file asks the
        # operator. Count them once a mission needs it, without those that echo their arguments.
        self._sizes |= {f" {page[key]} " for key in ("width", "height") if page.get(key)}
        texts = [page.get(key) for key in ("title", "active_app", "text")]
        texts += [*(page.get("headings") or []), *(page.get("values") or [])]
        for node in [*(page.get("nodes") or []), *(page.get("elements") or [])]:
            texts += [node.get(key) for key in ("label", "name", "value")]
        for text in texts:
            words = f" {value_words(text)} " if isinstance(text, str) else "  "
            for typed in self._invented:
                # A long value is shown cut off, so its beginning counts as typed too.
                words = "  " if typed.startswith(words.rstrip()) else words.replace(typed, " | ")
            if words.strip():
                self._shown.add(words)

    def _without_source(self, completion: ModelCompletion, state: _GraphState) -> tuple[str, ...]:
        """Numbers of the final answer, or a short answer itself, that nothing accounts for.

        shortcut: a made-up word inside a sentence is not found, because the sentence's own words
        have no source either. Ask for the bare value if that matters.
        """
        words = value_words(completion.answer or "")
        sources = [f" {value_words(str(state['objective']))} ", *self._shown, *self._sizes]
        sources += self._invented  # Typed, so the operator approved it.
        for item in state.get("observations") or []:
            # Pages are in ``_shown`` already, without their sizes and positions.
            if not str(item.get("tool_id")).startswith(("host_", "browser_")):
                output = json.dumps(item.get("output"), ensure_ascii=False, default=str)
                sources.append(f" {value_words(output)} ")
        values = [word for word in dict.fromkeys(words.split()) if word[-1].isdigit()]
        bare = completion.disposition == FinishDisposition.ANSWER_PRODUCED.value
        if bare and not values and 0 < len(words.split()) <= _SHORT_ANSWER_WORDS:
            values = [] if words in _PLAIN_ANSWERS else [words]
        return tuple(
            value for value in values if not any(f" {value} " in source for source in sources)
        )

    def _trace_value(self, action: ActionDescriptor, state: _GraphState) -> ActionDescriptor:
        """Say if the text to type is in the objective or was on screen.

        It does not say that the value is the right one, or that its source is trusted.
        """
        if action.has_source is None:
            return action
        text = str(action.arguments.get("text") or "")
        words = f" {value_words(text)} "
        sources = (f" {value_words(str(state['objective']))} ", *self._shown)
        if not text.strip() or (words.strip() and any(words in source for source in sources)):
            return replace(action, has_source=True)
        reason = UNSOURCED
        if action.risk is not RiskLevel.REVERSIBLE:
            reason = f"{action.reason}; {UNSOURCED}"
        return replace(action, has_source=False, reason=reason)

    # --- observations ------------------------------------------------------------------

    def _redact(self, value: dict[str, Any] | None) -> dict[str, Any]:
        if value is None:
            return {}
        if not self._policy.redact_sensitive_fields:
            return value
        terms = tuple(self._policy.sensitive_field_patterns)
        return cast(dict[str, Any], redact_value(value, terms))

    def _observed(
        self, state: _GraphState, tool_id: str, arguments: dict[str, Any], output: dict[str, Any]
    ) -> _GraphState:
        observation = {
            "tool_id": tool_id,
            "ok": True,
            "action_id": f"act-{self._step:04d}",
            "arguments": arguments,
            "output": self._redact(output),
        }
        return {
            "observations": [*(state.get("observations") or []), observation],
            "error_class": None,
            "error_detail": None,
            "route": "checkpoint",
        }

    def _refused(
        self, state: _GraphState, tool_id: str, arguments: dict[str, Any], code: str, message: str
    ) -> _GraphState:
        text = redact_text(message)
        self._note_outcome(ok=False)
        observation = {
            "tool_id": tool_id,
            "ok": False,
            "action_id": f"act-{self._step:04d}",
            "arguments": arguments,
            "error_class": code,
            "error": text,
        }
        return {
            "observations": [*(state.get("observations") or []), observation],
            "error_class": code,
            "error_detail": text,
            "route": "checkpoint",
        }
