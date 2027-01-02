"""Live session: cancellation, approval, steering, pause, budgets, and teardown."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from virtual_insanity.core.errors import (
    InvalidModelResponseError,
    ProviderError,
    ToolError,
    VirtualInsanityError,
)
from virtual_insanity.core.live_session import (
    LiveEvent,
    LiveEventType,
    LiveResult,
    LiveSession,
    ScreenCheck,
    SessionState,
)
from virtual_insanity.execution.autonomy import (
    REDACTED,
    ActionDescriptor,
    ActionKind,
    ActionPermit,
    ActionTarget,
    ApprovalDecision,
    AutonomyMode,
    classify_action,
)
from virtual_insanity.execution.base import require_permit
from virtual_insanity.execution.policy import load_policy
from virtual_insanity.execution.tool_actuator import ToolActuator
from virtual_insanity.models.base import ModelCompletion, ModelRequest
from virtual_insanity.models.ollama import OllamaProvider
from virtual_insanity.models.scripted import ScriptedProvider
from virtual_insanity.observability.events import EventType
from virtual_insanity.observability.local_sink import MemorySink

ROOT = Path(__file__).resolve().parents[2]
ASK, DRIVE = AutonomyMode.ASK_RISKY, AutonomyMode.DRIVE
ACCEPT, DECLINE, CANCEL = ApprovalDecision


def press(label: str, **extra: Any) -> ModelCompletion:
    return ModelCompletion(
        kind="tool",
        provider="scripted",
        model_id="scripted",
        tool_id="press",
        arguments={"label": label, **extra},
    )


def finish(answer: str = "done") -> ModelCompletion:
    return ModelCompletion(
        kind="finish",
        provider="scripted",
        model_id="scripted",
        answer=answer,
        disposition="objective_completed",
    )


class RecordingProvider(ScriptedProvider):
    """Scripted completions that also keep what the model was shown."""

    def __init__(
        self, script: list[ModelCompletion], hook: Callable[[int], None] | None = None
    ) -> None:
        super().__init__(script)
        self.requests: list[ModelRequest] = []
        self._hook = hook

    def complete(self, request: ModelRequest) -> ModelCompletion:
        self.requests.append(request)
        if self._hook is not None:
            self._hook(len(self.requests))
        return super().complete(request)


class Panel:
    """A minimal actuator: a panel of labelled buttons that records real presses."""

    def __init__(self, on_press: Callable[[str], None] | None = None) -> None:
        self.pressed: list[str] = []
        self.closed = 0
        self.taken_over = False
        self.generation = 0
        self._on_press = on_press

    def tools(self) -> list[dict[str, Any]]:
        return [{"tool_id": "press"}]

    def origins(self) -> frozenset[str]:
        return frozenset()

    def view(self) -> dict[str, Any] | None:
        return None

    def describe(self, tool_id: str, arguments: dict[str, Any]) -> ActionDescriptor:
        if tool_id != "press":
            raise ToolError("no such tool", code="unknown_tool")
        window = f"generation-{self.generation}"
        target = ActionTarget(label=str(arguments["label"]), role="button", window=window)
        return classify_action(tool_id, arguments, ActionKind.ACTIVATE, target)

    def perform(self, action: ActionDescriptor, permit: ActionPermit) -> dict[str, Any]:
        require_permit(action, permit)
        label = str(action.arguments["label"])
        if self._on_press is not None:
            self._on_press(label)
        self.pressed.append(label)
        return {"pressed": label}

    def show_hint(self, action: ActionDescriptor) -> dict[str, Any]:
        return {"kind": "point"}

    def user_took_over(self) -> bool:
        return self.taken_over

    def fast_action(self, name: str, argument: str | None) -> tuple[str, dict[str, Any]] | None:
        return ("press", {"label": "Scroll down"}) if name == "scroll_down" else None

    def close(self) -> None:
        self.closed += 1


def make(
    script: list[ModelCompletion],
    *,
    panel: Panel | None = None,
    hook: Callable[[int], None] | None = None,
    **options: Any,
) -> tuple[LiveSession, Panel, RecordingProvider]:
    panel = panel or Panel()
    provider = RecordingProvider(script, hook)
    session = LiveSession(provider=provider, actuator=panel, policy=load_policy(), **options)
    return session, panel, provider


def kinds(session: LiveSession) -> list[str]:
    return [event.type.value for event in session.events]


# --- normal run ------------------------------------------------------------------------


def test_multi_step_run_emits_ordered_events_and_tears_down_once() -> None:
    session, panel, _ = make([press("Bold"), press("Italic"), finish()])
    result = session.run("format")
    assert (result.state, result.answer, result.steps) == (SessionState.COMPLETED, "done", 3)
    assert result.verification_status == "unverified"
    assert panel.pressed == ["Bold", "Italic"] and panel.closed == 1
    assert kinds(session) == [
        "state_changed",
        *["action_proposed", "step_completed"] * 2,
        "state_changed",
        "completed",
    ]
    assert [event.sequence for event in session.events] == list(range(1, 8))
    with pytest.raises(VirtualInsanityError):
        session.run("again")
    session.cancel()
    assert session.state is SessionState.COMPLETED and panel.closed == 1


def test_existing_scripted_cases_run_through_the_registry() -> None:
    cases = [
        json.loads(line)
        for line in (ROOT / "evals/cases/agent-scripted.jsonl").read_text("utf-8").splitlines()
    ]
    ran = 0
    for case in cases:
        if case["expect_status"] != "succeeded" or not case.get("expect_answer"):
            continue
        script = [ModelCompletion.model_validate(item) for item in case["script"]]
        for item in script:
            if item.kind == "finish" and item.disposition is None:
                item.disposition = "answer_produced"
        session = LiveSession(
            provider=ScriptedProvider(script),
            actuator=ToolActuator(policy=load_policy()),
            policy=load_policy(),
        )
        result = session.run(case["objective"])
        assert result.state is SessionState.COMPLETED, case["id"]
        assert result.answer == case["expect_answer"], case["id"]
        steps = [event for event in session.events if event.type is LiveEventType.STEP_COMPLETED]
        assert steps and all(event.ok for event in steps), case["id"]
        ran += 1
    assert ran >= 3


def test_unregistered_tools_are_refused_by_the_registry_actuator() -> None:
    shell = ModelCompletion(
        kind="tool", provider="s", model_id="s", tool_id="shell", arguments={"cmd": "id"}
    )
    session = LiveSession(
        provider=ScriptedProvider([shell, finish()]),
        actuator=ToolActuator(policy=load_policy()),
        policy=load_policy(),
        mode=DRIVE,
    )
    assert session.run("open a shell").state is SessionState.COMPLETED
    proposed = [event for event in session.events if event.type is LiveEventType.ACTION_PROPOSED]
    assert [event.code for event in proposed] == ["unknown_tool"]
    assert "step_completed" not in kinds(session)


def test_success_claimed_without_any_action_is_questioned_once() -> None:
    session, _, provider = make([finish(), finish("it was already so")])
    assert session.run("make it bold").answer == "it was already so"
    assert "you took no action" in str(provider.requests[1].last_error_detail)
    session, _, provider = make([press("Send"), finish()])
    held = session.run("send it")
    assert held.approval_id
    session.resolve_approval(held.approval_id, DECLINE)
    assert len(provider.requests) == 2  # A refused attempt is an attempt.


def test_every_turn_accepts_only_an_action() -> None:
    class Dead(Panel):
        def perform(self, action: ActionDescriptor, permit: ActionPermit) -> dict[str, Any]:
            return {**super().perform(action, permit), "performed": True, "changed": False}

    session, _, provider = make([press("Dead"), ending("execution_blocked")], panel=Dead())
    session.run("press Dead")
    assert all(item.structured for item in provider.requests)
    assert provider.requests[1].last_error_class == "no_observed_effect"


# --- cancellation ----------------------------------------------------------------------


def test_cancel_during_an_action_stops_the_rest_and_tears_down() -> None:
    session: LiveSession
    panel = Panel(lambda label: session.cancel() if label == "two" else None)
    session, panel, provider = make([press("one"), press("two"), press("three")], panel=panel)
    result = session.run("press all")
    assert result.state is SessionState.CANCELED
    assert panel.pressed == ["one", "two"] and panel.closed == 1
    assert len(provider.requests) == 2
    assert kinds(session)[-2:] == ["state_changed", "canceled"]


def test_cancel_during_a_model_call_discards_its_proposal() -> None:
    session: LiveSession
    session, panel, _ = make([press("one")], hook=lambda _count: session.cancel())
    assert session.run("press").state is SessionState.CANCELED
    assert panel.pressed == [] and panel.closed == 1


def test_cancel_drops_the_model_request_at_once() -> None:
    """A slow model must not hold a canceled session, and the server must see the client leave."""

    asked, left = threading.Event(), threading.Event()

    class Slow(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self._answer({"models": [{"name": "m"}]})

        def do_POST(self) -> None:
            self.rfile.read(int(self.headers["Content-Length"]))
            if self.path == "/api/show":
                return self._answer({"capabilities": ["tools", "completion"]})
            asked.set()
            self.connection.settimeout(10)
            if self.connection.recv(1) == b"":  # Returns when the client hangs up.
                left.set()

        def _answer(self, body: dict[str, Any]) -> None:
            raw = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *_: Any) -> None: ...

    server = ThreadingHTTPServer(("127.0.0.1", 0), Slow)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    provider = OllamaProvider(
        "m", base_url=f"http://127.0.0.1:{server.server_port}", action_protocol="ollama_tools"
    )
    session = LiveSession(provider=provider, actuator=(panel := Panel()), policy=load_policy())
    results: list[LiveResult] = []
    worker = threading.Thread(target=lambda: results.append(session.run("press")))
    worker.start()
    try:
        assert asked.wait(5)
        started = time.monotonic()
        session.cancel()
        worker.join(5)
        assert time.monotonic() - started < 2 and left.wait(2)
        assert results[0].state is SessionState.CANCELED and results[0].error_code is None
        assert panel.pressed == [] and panel.closed == 1
    finally:
        server.shutdown()
        server.server_close()


def test_cancel_from_another_thread() -> None:
    entered, release = threading.Event(), threading.Event()

    def block(_label: str) -> None:
        entered.set()
        assert release.wait(5)

    session, panel, _ = make([press("one"), press("two")], panel=Panel(block))
    results: list[LiveResult] = []
    worker = threading.Thread(target=lambda: results.append(session.run("press")))
    worker.start()
    assert entered.wait(5)
    session.cancel()
    assert panel.closed == 0, "teardown must wait for the action in flight"
    release.set()
    worker.join(5)
    assert results[0].state is SessionState.CANCELED
    assert panel.pressed == ["one"] and panel.closed == 1


def test_cancel_before_start() -> None:
    session, panel, provider = make([press("one")])
    session.cancel()
    assert session.result().state is SessionState.CANCELED and panel.closed == 1
    with pytest.raises(VirtualInsanityError):
        session.run("press")
    assert provider.requests == []


@pytest.mark.parametrize(
    ("gap", "canceled"), [(0.0, True), (0.3, True), (0.5, True), (0.51, False), (3.0, False)]
)
def test_double_escape_window(gap: float, canceled: bool) -> None:
    now = [100.0]
    session, panel, _ = make([], escape_window_seconds=0.5, clock=lambda: now[0])
    assert session.register_escape_press() is False
    now[0] += gap
    assert session.register_escape_press() is canceled
    assert (session.state is SessionState.CANCELED) is canceled
    assert panel.closed == int(canceled)
    if canceled:
        assert session.result().hold_reason == "double_escape"
    else:
        # A late press opens a new window instead of being ignored.
        now[0] += 0.1
        assert session.register_escape_press() is True


# --- teardown on failure ---------------------------------------------------------------


def test_provider_failure_is_reported_and_tears_down() -> None:
    session, panel, _ = make([press("one")])
    result = session.run("press")
    assert (result.state, result.error_code) == (SessionState.FAILED, "provider_error")
    assert panel.pressed == ["one"] and panel.closed == 1
    assert kinds(session)[-1] == "failed"


def test_unexpected_exception_tears_down_and_propagates() -> None:
    def explode(_label: str) -> None:
        raise RuntimeError("password=hunter2")

    session, panel, _ = make([press("one")], panel=Panel(explode))
    with pytest.raises(RuntimeError):
        session.run("press")
    assert session.state is SessionState.FAILED and panel.closed == 1
    assert "hunter2" not in "".join(event.model_dump_json() for event in session.events)


def test_failing_listener_still_tears_down() -> None:
    def listener(event: LiveEvent) -> None:
        if event.type is LiveEventType.ACTION_PROPOSED:
            raise RuntimeError("ui crashed")

    session, panel, _ = make([press("one")], on_event=listener)
    with pytest.raises(RuntimeError):
        session.run("press")
    assert panel.closed == 1 and panel.pressed == []


def test_tool_error_is_returned_to_the_model() -> None:
    def fail(_label: str) -> None:
        raise ToolError("button is stuck")

    session, _, provider = make([press("one"), finish("gave up")], panel=Panel(fail))
    assert session.run("press").answer == "gave up"
    assert provider.requests[1].last_error_detail == "button is stuck"


# --- approval --------------------------------------------------------------------------


def test_accept_resumes_at_the_paused_step_without_repeating_others() -> None:
    session, panel, provider = make([press("Bold"), press("Send"), press("Italic"), finish()])
    held = session.run("send it")
    assert held.state is SessionState.AWAITING_APPROVAL and held.approval_id
    assert panel.pressed == ["Bold"] and panel.closed == 0
    event = session.events[-1]
    assert event.type is LiveEventType.APPROVAL_REQUIRED
    assert (event.target_label, event.approval_id) == ("Send", held.approval_id)
    result = session.resolve_approval(held.approval_id, ACCEPT)
    assert result.state is SessionState.COMPLETED
    assert panel.pressed == ["Bold", "Send", "Italic"] and panel.closed == 1
    assert len(provider.requests) == 4
    assert held.approval_id not in "".join(item.model_dump_json() for item in provider.requests)


def test_decline_skips_only_that_action_and_tells_the_model() -> None:
    session, panel, provider = make([press("Send"), press("Bold"), finish()])
    held = session.run("send it")
    assert held.approval_id
    assert session.resolve_approval(held.approval_id, DECLINE).state is SessionState.COMPLETED
    assert panel.pressed == ["Bold"]
    assert provider.requests[1].last_error_class == "approval_declined"


def test_the_operator_is_not_asked_forever() -> None:
    session, panel, provider = make([*[press("Send")] * 4, finish()])
    held = session.run("send it")
    for _ in range(2):
        assert held.state is SessionState.AWAITING_APPROVAL and held.approval_id
        held = session.resolve_approval(held.approval_id, DECLINE)
    assert held.state is SessionState.COMPLETED and panel.pressed == []
    assert provider.requests[4].last_error_class == "approval_declined"


def test_new_guidance_lets_a_declined_action_be_asked_again() -> None:
    session, panel, _ = make([*[press("Send")] * 3, finish()])
    held = session.run("send it")
    assert held.approval_id
    held = session.resolve_approval(held.approval_id, DECLINE)
    assert held.approval_id
    session.steer("I changed my mind, send it")
    held = session.resolve_approval(held.approval_id, DECLINE)
    assert held.state is SessionState.AWAITING_APPROVAL and held.approval_id
    session.resolve_approval(held.approval_id, ACCEPT)
    assert panel.pressed == ["Send"]


def test_cancel_decision_ends_the_session() -> None:
    session, panel, provider = make([press("Send"), press("Bold")])
    held = session.run("send it")
    assert held.approval_id
    result = session.resolve_approval(held.approval_id, CANCEL)
    assert (result.state, result.hold_reason) == (SessionState.CANCELED, "approval_canceled")
    assert panel.pressed == [] and panel.closed == 1 and len(provider.requests) == 1


def test_double_escape_while_awaiting_approval() -> None:
    session, panel, _ = make([press("Send")])
    held = session.run("send it")
    session.register_escape_press()
    assert session.register_escape_press()
    assert session.state is SessionState.CANCELED and panel.closed == 1
    with pytest.raises(VirtualInsanityError):
        session.resolve_approval(str(held.approval_id), ACCEPT)
    assert panel.pressed == []


def test_wrong_approval_id_leaves_the_session_waiting() -> None:
    session, panel, _ = make([press("Send"), finish()])
    held = session.run("send it")
    with pytest.raises(VirtualInsanityError):
        session.resolve_approval("accept", ACCEPT)
    assert session.state is SessionState.AWAITING_APPROVAL and panel.pressed == []
    assert held.approval_id
    session.resolve_approval(held.approval_id, ACCEPT)
    assert panel.pressed == ["Send"]


def test_target_that_changes_after_approval_is_not_pressed() -> None:
    session, panel, provider = make([press("Send"), finish()])
    held = session.run("send it")
    panel.generation += 1
    assert held.approval_id
    assert session.resolve_approval(held.approval_id, ACCEPT).state is SessionState.COMPLETED
    assert panel.pressed == []
    assert provider.requests[1].last_error_class == "stale_element"


def test_expired_approval_is_treated_as_declined() -> None:
    now = [0.0]
    session, panel, provider = make(
        [press("Send"), finish()], approval_ttl_seconds=5, clock=lambda: now[0]
    )
    held = session.run("send it")
    now[0] = 6.0
    assert held.approval_id
    session.resolve_approval(held.approval_id, ACCEPT)
    assert panel.pressed == []
    assert provider.requests[1].last_error_detail == "the approval expired"


def test_listener_may_answer_the_approval_immediately() -> None:
    session: LiveSession

    def listener(event: LiveEvent) -> None:
        if event.approval_id is not None:
            session.resolve_approval(event.approval_id, ACCEPT)

    session, panel, _ = make([press("Send"), press("Pay"), finish()], on_event=listener)
    assert session.run("send and pay").state is SessionState.COMPLETED
    assert panel.pressed == ["Send", "Pay"] and panel.closed == 1


def test_model_cannot_approve_itself() -> None:
    script = [press("Send", approved=True, approval="accept"), press("Send", mode="drive")]
    session, panel, _ = make(script)
    assert session.run("send it").state is SessionState.AWAITING_APPROVAL
    assert panel.pressed == []
    session.cancel()


# --- modes -----------------------------------------------------------------------------


@pytest.mark.parametrize("mode", [AutonomyMode.DRY_RUN, AutonomyMode.GUIDE])
def test_non_acting_modes_never_act(mode: AutonomyMode) -> None:
    session, panel, _ = make([press("Bold"), press("Send"), finish()], mode=mode)
    assert session.run("format and send").state is SessionState.COMPLETED
    assert panel.pressed == []
    hints = [event for event in session.events if event.type is LiveEventType.OVERLAY_HINT]
    assert len(hints) == (2 if mode is AutonomyMode.GUIDE else 0)
    assert "step_completed" not in kinds(session)


def test_drive_blocks_what_the_policy_does_not_allow() -> None:
    session, panel, provider = make([press("Bold"), press("Send"), finish()], mode=DRIVE)
    assert session.run("format and send").state is SessionState.COMPLETED
    assert panel.pressed == ["Bold"]
    assert provider.requests[2].last_error_class == "autonomy_restricted"


def test_session_cannot_widen_the_policy_mode() -> None:
    policy = load_policy().model_copy(update={"autonomy_mode": AutonomyMode.GUIDE})
    session = LiveSession(
        provider=ScriptedProvider(), actuator=Panel(), policy=policy, mode=AutonomyMode.DRIVE
    )
    assert session.mode is AutonomyMode.GUIDE


# --- steering, pause, takeover, fast path ----------------------------------------------


def test_steering_reaches_the_next_call_and_keeps_context() -> None:
    session: LiveSession

    def hook(count: int) -> None:
        if count == 2:
            session.steer("use blue instead")

    session, panel, provider = make([press("one"), press("two"), finish()], hook=hook)
    assert session.run("paint").state is SessionState.COMPLETED
    assert "blue" not in provider.requests[1].objective
    assert provider.requests[2].objective == "paint\n\nOperator update: use blue instead"
    assert [item["tool_id"] for item in provider.requests[2].observations] == ["press"] * 2
    assert panel.pressed == ["one", "two"]


def test_steering_that_arrives_during_a_finish_is_not_lost() -> None:
    session: LiveSession

    def hook(count: int) -> None:
        if count == 1:
            session.steer("also press two")

    session, panel, _ = make([finish("early"), press("two"), finish("late")], hook=hook)
    assert session.run("work").answer == "late"
    assert panel.pressed == ["two"]


def test_steering_while_awaiting_approval() -> None:
    session, _, provider = make([press("Send"), finish()])
    held = session.run("send it")
    session.steer("do not send anything")
    assert held.approval_id
    session.resolve_approval(held.approval_id, DECLINE)
    assert "do not send anything" in provider.requests[1].objective


def test_pause_and_resume_do_not_repeat_steps() -> None:
    session: LiveSession
    panel = Panel(lambda label: session.pause() if label == "one" else None)
    session, panel, provider = make([press("one"), press("two"), finish()], panel=panel)
    held = session.run("press")
    assert (held.state, held.hold_reason) == (SessionState.PAUSED, "paused")
    assert panel.pressed == ["one"] and len(provider.requests) == 1 and panel.closed == 0
    assert session.resume().state is SessionState.COMPLETED
    assert panel.pressed == ["one", "two"]


def test_takeover_holds_until_the_user_lets_go() -> None:
    session, panel, provider = make([press("one"), finish()])
    panel.taken_over = True
    assert session.run("press").hold_reason == "user_takeover"
    assert session.resume().state is SessionState.PAUSED
    assert provider.requests == [] and panel.pressed == []
    panel.taken_over = False
    assert session.resume().state is SessionState.COMPLETED
    assert panel.pressed == ["one"]


def test_takeover_between_proposal_and_action_drops_the_action() -> None:
    panel = Panel()

    def hook(count: int) -> None:
        panel.taken_over = count == 1

    session, _, provider = make([press("one"), press("two"), finish()], panel=panel, hook=hook)
    assert session.run("press").state is SessionState.PAUSED
    assert panel.pressed == []
    panel.taken_over = False
    session.resume()
    assert panel.pressed == ["two"] and len(provider.requests) == 3


def test_fast_command_runs_without_a_model() -> None:
    session, panel, provider = make([])
    result = session.run("Scroll down.")
    assert result.state is SessionState.COMPLETED and panel.pressed == ["Scroll down"]
    assert provider.requests == [] and panel.closed == 1


def test_fast_command_failure_is_not_reported_as_success() -> None:
    def fail(_label: str) -> None:
        raise ToolError("nothing to scroll")

    session, _, _ = make([], panel=Panel(fail))
    result = session.run("scroll down")
    assert (result.state, result.error_message) == (SessionState.FAILED, "nothing to scroll")


def test_unsupported_fast_command_uses_the_model() -> None:
    session, _, provider = make([finish("closed")] * 2)
    assert session.run("close tab").answer == "closed"
    assert provider.requests[0].objective == "close tab"


def test_mid_session_commands() -> None:
    session: LiveSession

    def hook(count: int) -> None:
        if count == 1:
            assert session.command("scroll down") is not None
            assert session.command("prefer the left panel") is None
        if count == 2:
            session.command("stop")

    session, panel, provider = make([press("one"), press("two")], hook=hook)
    assert session.run("work").state is SessionState.CANCELED
    assert panel.pressed == ["one", "Scroll down"]
    assert "prefer the left panel" in provider.requests[1].objective


# --- limits and privacy ----------------------------------------------------------------


def test_budgets_end_the_session() -> None:
    session, panel, _ = make([press("one")] * 5, max_steps=2)
    result = session.run("press")
    assert (result.state, result.error_code) == (SessionState.FAILED, "budget_exceeded")
    assert len(panel.pressed) == 2 and panel.closed == 1


def test_waiting_for_the_operator_does_not_use_session_time() -> None:
    now = [0.0]

    def work(_label: str) -> None:
        now[0] += 3

    session, panel, _ = make(
        [press("Send"), press("Bold"), press("Late")],
        panel=Panel(work),
        timeout_seconds=5,
        approval_ttl_seconds=1_000,
        clock=lambda: now[0],
    )
    held = session.run("send")
    now[0] += 500
    assert held.approval_id
    result = session.resolve_approval(held.approval_id, ACCEPT)
    assert result.error_message == "session time exhausted"
    assert panel.pressed == ["Send", "Bold"]


@pytest.mark.parametrize(("unreadable", "ends"), [(2, "completed"), (3, "failed")])
def test_a_reply_the_provider_cannot_read_is_asked_again(unreadable: int, ends: str) -> None:
    """Prose instead of a finish call must not end a session whose work is done."""

    def refuse(count: int) -> None:
        if 1 < count <= 1 + unreadable:
            raise InvalidModelResponseError("native tool response had no tool call")

    session, panel, provider = make([press("Bold"), finish()], hook=refuse)
    result = session.run("press")
    assert result.state.value == ends and panel.pressed == ["Bold"]
    if ends == "completed":
        assert provider.requests[2].last_error_class == "invalid_model_response"
        roles = [item.prompt_role for item in provider.requests]
        assert roles == ["act", "act", "repair", "repair"]
    else:
        assert result.error_code == "invalid_model_response"


@pytest.mark.parametrize("changed", [True, False])
def test_the_retry_says_when_the_last_action_changed_nothing(changed: bool) -> None:
    class Screen(Panel):
        def perform(self, action: ActionDescriptor, permit: ActionPermit) -> dict[str, Any]:
            return {**super().perform(action, permit), "performed": True, "changed": changed}

    def refuse(count: int) -> None:
        if count == 2:
            raise InvalidModelResponseError("native tool response had no tool call")

    session, _, provider = make([press("Bold"), finish()], panel=Screen(), hook=refuse)
    session.run("press")
    detail = provider.requests[2].last_error_detail or ""
    assert ("changed nothing on screen" in detail) is not changed


def test_repeated_invalid_responses_fail() -> None:
    invalid = ModelCompletion(kind="invalid", provider="s", model_id="s")
    no_disposition = ModelCompletion(kind="finish", provider="s", model_id="s", answer="ok")
    session, _, _ = make([invalid, no_disposition, invalid, finish()])
    assert session.run("press").error_code == "invalid_model_response"


def test_secrets_stay_out_of_events_traces_and_model_context() -> None:
    sink = MemorySink()
    script = [press("Bold", note="password=hunter2"), press("Password", text="hunter2")]
    session, _, provider = make([*script, finish()], trace_sink=sink)
    held = session.run("fill the form")
    assert held.approval_id
    session.resolve_approval(held.approval_id, ACCEPT)
    assert "hunter2" not in "".join(event.model_dump_json() for event in session.events)
    assert "hunter2" not in "".join(item.model_dump_json() for item in provider.requests)
    traces = [event.model_dump_json() for event in sink.events]
    assert not any(word in "".join(traces) for word in ("hunter2", "Bold", "fill the form"))
    assert sink.events[-1].event_type is EventType.MISSION_COMPLETED


def test_provider_error_type_is_preserved() -> None:
    def hook(_count: int) -> None:
        raise ProviderError("provider timed out", code="provider_timeout")

    session, panel, _ = make([finish()], hook=hook)
    assert session.run("press").error_code == "provider_timeout"
    assert panel.closed == 1


# --- completion ------------------------------------------------------------------------


class Screen(Panel):
    """A panel whose status text can be read back."""

    def __init__(self, status: str = "plain", **node: Any) -> None:
        super().__init__(self._react)
        self.status, self.node = status, node

    def _react(self, label: str) -> None:
        if label == "Bold":
            self.status = "bold"

    def view(self) -> dict[str, Any] | None:
        node = {"node_id": "s", "role": "text", "label": "Status", "value": self.status}
        return {"nodes": [{**node, **self.node}]}


def ending(disposition: str) -> ModelCompletion:
    return finish().model_copy(update={"disposition": disposition})


def finished(
    screen: Screen, script: list[ModelCompletion], *, value: str = "bold"
) -> tuple[LiveResult, RecordingProvider]:
    checks = [ScreenCheck(label="Status", value=value)]
    session, _, provider = make(script, panel=screen, expect_screen=checks)
    return session.run("make it bold"), provider


@pytest.mark.parametrize("label", ["objective_completed", "answer_produced"])
def test_a_met_objective_is_verified_whatever_success_label_the_model_chose(label: str) -> None:
    result, provider = finished(Screen(), [press("Bold"), ending(label)])
    assert (result.verification_status, result.objective_state) == ("verified", "satisfied")
    assert result.disposition == "objective_completed" and result.proposed_disposition == label
    assert [item.kind for item in result.interventions] == (
        [] if label == "objective_completed" else ["label_corrected"]
    )
    # The model never learns what the caller checks.
    assert all("ScreenCheck" not in item.model_dump_json() for item in provider.requests)


def test_a_false_claim_is_questioned_once_and_never_becomes_a_success() -> None:
    result, provider = finished(Screen(), [finish(), finish()])
    assert result.disposition == "insufficient_evidence"
    assert (result.verification_status, result.proposed_disposition) == (
        "failed",
        "objective_completed",
    )
    assert provider.requests[1].last_error_class == "objective_not_met"
    assert "bold" not in str(provider.requests[1].last_error_detail)
    assert [item.kind for item in result.interventions] == ["objective_not_met", "claim_rejected"]


def test_a_questioned_model_can_still_finish_the_work() -> None:
    result, _ = finished(Screen(), [finish(), press("Bold"), finish()])
    assert result.verification_status == "verified"
    first = result.interventions[0]
    assert (first.next_proposal, first.next_ok) == ("press", True)


def test_after_an_action_success_has_one_label() -> None:
    session, _, _ = make([press("Bold"), ending("answer_produced")])
    result = session.run("make it bold")
    assert (result.disposition, result.proposed_disposition) == (
        "objective_completed",
        "answer_produced",
    )
    assert result.verification_status == "unverified"  # A label is no evidence.
    assert [item.kind for item in result.interventions] == ["label_corrected"]

    session, _, _ = make([ending("answer_produced")])  # Nothing done: only a question.
    assert session.run("is it bold?").disposition == "answer_produced"
    session, _, _ = make([press("Bold"), ending("execution_blocked")])
    assert session.run("make it bold").disposition == "execution_blocked"


@pytest.mark.parametrize("label", ["execution_blocked", "capability_unavailable"])
def test_a_refusal_is_never_turned_into_success(label: str) -> None:
    result, _ = finished(Screen("bold"), [ending(label)])
    assert result.disposition == label and result.verification_status == "unverified"
    assert result.objective_state == "satisfied"


def test_a_value_that_cannot_be_read_proves_nothing() -> None:
    result, _ = finished(Screen(value=REDACTED), [finish()])
    assert (result.verification_status, result.objective_state) == ("unverified", "unknown")
    assert result.disposition == "objective_completed"


def test_a_missing_control_does_not_count_as_an_empty_one() -> None:
    result, _ = finished(Screen(label="Other"), [finish(), finish()], value="")
    assert result.verification_status == "failed"


def test_cancel_during_the_check_wins() -> None:
    checks = [ScreenCheck(label="Status", value="bold")]
    session, _, _ = make(
        [finish()], panel=Screen("bold"), hook=lambda _: session.cancel(), expect_screen=checks
    )
    result = session.run("make it bold")
    assert result.state is SessionState.CANCELED and result.verification_status == "unverified"


def test_a_model_that_keeps_proposing_a_declined_action_is_stopped() -> None:
    session, panel, provider = make([press("Send")] * 9)
    held = session.run("send it")
    for _ in range(2):
        assert held.approval_id
        held = session.resolve_approval(held.approval_id, DECLINE)
    assert held.state is SessionState.FAILED and held.error_code == "approval_declined"
    asked = [item for item in session.events if item.type is LiveEventType.APPROVAL_REQUIRED]
    assert len(asked) == 2 and len(provider.requests) == 5 and panel.pressed == []


def test_aiming_differently_at_a_declined_target_does_not_ask_again() -> None:
    session, _, _ = make([press("Send", x=n, y=n) for n in range(5)])
    held = session.run("send it")
    for _ in range(2):
        assert held.approval_id
        held = session.resolve_approval(held.approval_id, DECLINE)
    assert held.error_code == "approval_declined"
