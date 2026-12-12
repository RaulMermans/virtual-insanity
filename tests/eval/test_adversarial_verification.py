from __future__ import annotations

from virtual_insanity.core.contracts import AnswerAcceptance, MissionRequest, TerminalStatus
from virtual_insanity.core.graph import run_mission
from virtual_insanity.models.base import ModelCompletion
from virtual_insanity.models.scripted import ScriptedProvider
from virtual_insanity.observability.local_sink import MemorySink


def _run(objective: str, completions: list[ModelCompletion], **kwargs: object):
    return run_mission(
        MissionRequest(objective=objective, dry_run=False, **kwargs),  # type: ignore[arg-type]
        MemorySink(),
        provider=ScriptedProvider(completions),
    )


def test_unrelated_observation_cannot_verify() -> None:
    result = _run(
        "Calculate 2+2",
        [
            ModelCompletion(
                kind="tool",
                provider="scripted",
                model_id="scripted",
                tool_id="calculator",
                arguments={"expression": "100-1"},
            ),
            ModelCompletion(
                kind="finish",
                provider="scripted",
                model_id="scripted",
                answer="4",
            ),
        ],
        acceptance=AnswerAcceptance(number=4),
    )
    assert result.status is not TerminalStatus.SUCCEEDED
    assert result.verification_status.value != "verified"


def test_wrong_artifact_content_not_verified(tmp_path) -> None:  # type: ignore[no-untyped-def]
    result = _run(
        "Write the number four",
        [
            ModelCompletion(
                kind="tool",
                provider="scripted",
                model_id="scripted",
                tool_id="artifact_write",
                arguments={
                    "relative_path": "out.txt",
                    "content": "99",
                    "content_type": "text/plain",
                },
            ),
            ModelCompletion(
                kind="finish",
                provider="scripted",
                model_id="scripted",
                answer="4",
            ),
        ],
        workspace_write=True,
        acceptance=AnswerAcceptance(number=4),
    )
    assert result.artifacts
    assert result.status is not TerminalStatus.SUCCEEDED
    assert result.verification_status.value != "verified"
