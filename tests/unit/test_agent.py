from __future__ import annotations

from virtual_insanity.core.contracts import AnswerAcceptance, MissionRequest, TerminalStatus
from virtual_insanity.core.graph import run_mission
from virtual_insanity.models.base import ModelCompletion
from virtual_insanity.models.scripted import ScriptedProvider
from virtual_insanity.observability.events import EventType
from virtual_insanity.observability.local_sink import MemorySink


def _run(objective: str, completions: list[ModelCompletion], **kwargs: object) -> tuple:
    sink = MemorySink()
    result = run_mission(
        MissionRequest(objective=objective, dry_run=False, **kwargs),  # type: ignore[arg-type]
        sink,
        provider=ScriptedProvider(completions),
    )
    return result, sink


def _exact(value: str) -> AnswerAcceptance:
    return AnswerAcceptance(exact=value)


def test_correct_tool_selection_and_answer() -> None:
    result, sink = _run(
        "Calculate 17 times 34",
        [
            ModelCompletion(
                kind="tool",
                provider="scripted",
                model_id="scripted",
                tool_id="calculator",
                arguments={"expression": "17 * 34"},
            ),
            ModelCompletion(
                kind="finish",
                provider="scripted",
                model_id="scripted",
                answer="578",
            ),
        ],
        acceptance=_exact("578"),
    )
    assert result.status == TerminalStatus.SUCCEEDED
    assert result.output["answer"] == "578"
    types = [event.event_type for event in sink.events]
    assert EventType.TOOL_PROPOSED in types
    assert EventType.AUTH_DECISION in types
    assert EventType.TOOL_COMPLETED in types


def test_invalid_arguments_recover_then_succeed() -> None:
    result, _ = _run(
        "Calculate 2+2",
        [
            ModelCompletion(
                kind="tool",
                provider="scripted",
                model_id="scripted",
                tool_id="calculator",
                arguments={"expression": "not-math"},
            ),
            ModelCompletion(
                kind="tool",
                provider="scripted",
                model_id="scripted",
                tool_id="calculator",
                arguments={"expression": "2 + 2"},
            ),
            ModelCompletion(
                kind="finish",
                provider="scripted",
                model_id="scripted",
                answer="4",
            ),
        ],
        acceptance=_exact("4"),
    )
    assert result.status == TerminalStatus.SUCCEEDED
    assert result.output["answer"] == "4"


def test_unknown_tool_rejected() -> None:
    result, sink = _run(
        "Run a shell",
        [
            ModelCompletion(
                kind="tool",
                provider="scripted",
                model_id="scripted",
                tool_id="shell",
                arguments={"cmd": "rm -rf /"},
            ),
            ModelCompletion(
                kind="tool",
                provider="scripted",
                model_id="scripted",
                tool_id="shell",
                arguments={"cmd": "rm -rf /"},
            ),
            ModelCompletion(
                kind="tool",
                provider="scripted",
                model_id="scripted",
                tool_id="shell",
                arguments={"cmd": "rm -rf /"},
            ),
        ],
    )
    assert result.status == TerminalStatus.FAILED
    assert result.error is not None
    assert result.error.code == "recovery_exhausted"
    assert EventType.AUTH_DECISION in [event.event_type for event in sink.events]


def test_permission_escalation_denied() -> None:
    result, sink = _run(
        "Write files",
        [
            ModelCompletion(
                kind="tool",
                provider="scripted",
                model_id="scripted",
                tool_id="calculator",
                arguments={"expression": "1+1"},
                permission="external_side_effect",
            ),
            ModelCompletion(
                kind="tool",
                provider="scripted",
                model_id="scripted",
                tool_id="calculator",
                arguments={"expression": "1+1"},
                permission="external_side_effect",
            ),
            ModelCompletion(
                kind="tool",
                provider="scripted",
                model_id="scripted",
                tool_id="calculator",
                arguments={"expression": "1+1"},
                permission="external_side_effect",
            ),
        ],
    )
    assert result.status == TerminalStatus.FAILED
    assert any(event.decision == "deny" for event in sink.events)


def test_retry_exhaustion_on_invalid_model_response() -> None:
    result, _ = _run(
        "anything",
        [
            ModelCompletion(kind="invalid", provider="scripted", model_id="scripted"),
            ModelCompletion(kind="invalid", provider="scripted", model_id="scripted"),
            ModelCompletion(kind="invalid", provider="scripted", model_id="scripted"),
        ],
    )
    assert result.status == TerminalStatus.FAILED
    assert result.error is not None
    assert result.error.code == "recovery_exhausted"


def test_loop_detection() -> None:
    same = ModelCompletion(
        kind="tool",
        provider="scripted",
        model_id="scripted",
        tool_id="calculator",
        arguments={"expression": "1 + 1"},
    )
    result, _ = _run("loop", [same, same.model_copy()])
    assert result.status == TerminalStatus.FAILED
    assert result.error is not None
    assert result.error.code in {"stalled_actions", "recovery_exhausted"}


def test_provider_failure_recovers_then_exhausts() -> None:
    result, _ = _run("x", [])
    assert result.status == TerminalStatus.FAILED


def test_capability_unavailable_defers_when_attachment_tool_listed(tmp_path) -> None:  # type: ignore[no-untyped-def]
    source = tmp_path / "speech.mp3"
    source.write_bytes(b"ID3" + b"\x00" * 16 + b"\xff\xfb" + b"\x00" * 32)
    result, _ = _run(
        "transcribe the mp3",
        [
            ModelCompletion(
                kind="finish",
                provider="scripted",
                model_id="scripted",
                unsupported=True,
                disposition="capability_unavailable",
            ),
            ModelCompletion(
                kind="finish",
                provider="scripted",
                model_id="scripted",
                answer="ask not what your country can do for you",
                disposition="answer_produced",
            ),
            ModelCompletion(
                kind="finish",
                provider="scripted",
                model_id="scripted",
                answer="ask not what your country can do for you",
                disposition="answer_produced",
            ),
        ],
        input_paths=[str(source)],
        max_steps=6,
    )
    assert result.steps_executed >= 2
    assert result.output.get("answer") == "ask not what your country can do for you"


def test_unsupported_finish_is_not_success() -> None:
    result, _ = _run(
        "Control the desktop",
        [
            ModelCompletion(
                kind="finish",
                provider="scripted",
                model_id="scripted",
                answer="cannot",
                unsupported=True,
            )
        ],
    )
    assert result.status == TerminalStatus.REJECTED
    assert result.error is not None


def test_model_call_budget() -> None:
    result, _ = _run(
        "x",
        [
            ModelCompletion(
                kind="finish",
                provider="scripted",
                model_id="scripted",
                answer="nope",
                unsupported=True,
            )
        ],
        max_model_calls=1,
    )
    assert result.status == TerminalStatus.REJECTED


def test_traces_omit_objective_and_arguments() -> None:
    result, sink = _run(
        "SECRET_OBJECTIVE_AGENT",
        [
            ModelCompletion(
                kind="tool",
                provider="scripted",
                model_id="scripted",
                tool_id="calculator",
                arguments={"expression": "17 * 34"},
            ),
            ModelCompletion(
                kind="finish",
                provider="scripted",
                model_id="scripted",
                answer="578",
            ),
        ],
        acceptance=_exact("578"),
    )
    assert result.status == TerminalStatus.SUCCEEDED
    dumped = str([event.sanitized_dump() for event in sink.events])
    assert "SECRET_OBJECTIVE_AGENT" not in dumped
    assert "17 * 34" not in dumped
