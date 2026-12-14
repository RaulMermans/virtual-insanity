from __future__ import annotations

import pytest
from pydantic import ValidationError

from virtual_insanity.core.contracts import (
    AnswerAcceptance,
    MissionRequest,
    MissionResult,
    TerminalStatus,
    VerificationStatus,
    utcnow,
)
from virtual_insanity.core.graph import run_mission
from virtual_insanity.core.verification import (
    GraderVerdict,
    VerificationContext,
    register_grader,
    unregister_grader,
    verify_finish,
)
from virtual_insanity.models.base import ModelCompletion
from virtual_insanity.models.scripted import ScriptedProvider
from virtual_insanity.observability.local_sink import MemorySink


def test_nonempty_answer_is_not_verified_success() -> None:
    status, vstatus, code, output, _evidence = verify_finish(
        answer="I did it",
        unsupported=False,
        observations=[],
        artifacts=[],
        artifacts_ok=None,
    )
    assert status is TerminalStatus.COMPLETED
    assert vstatus is VerificationStatus.UNVERIFIABLE
    assert code == "unverifiable"
    assert output["answer"] == "I did it"


def test_irrelevant_tool_evidence_is_not_verified() -> None:
    status, vstatus, _code, _output, evidence = verify_finish(
        answer="578",
        unsupported=False,
        observations=[{"ok": True, "output": {"value": 999}}],
        artifacts=[],
        artifacts_ok=None,
        acceptance=AnswerAcceptance(number=4),
    )
    assert status is not TerminalStatus.SUCCEEDED
    assert vstatus is not VerificationStatus.VERIFIED
    assert any(
        item.get("kind") == "objective_correct" and item.get("ok") is False for item in evidence
    )


def test_checksum_valid_artifact_is_not_objective_success() -> None:
    status, vstatus, _code, _output, evidence = verify_finish(
        answer="done",
        unsupported=False,
        observations=[],
        artifacts=[
            {
                "artifact_id": "out-001",
                "relative_path": "artifacts/a.txt",
                "sha256": "abc",
                "size_bytes": 2,
            }
        ],
        artifacts_ok=True,
    )
    assert status is TerminalStatus.COMPLETED
    assert vstatus is VerificationStatus.UNVERIFIABLE
    assert any(
        item.get("kind") == "artifact_integrity" and item.get("ok") is True for item in evidence
    )
    assert any(
        item.get("kind") == "objective_correct" and item.get("ok") is None for item in evidence
    )


def test_wrong_numeric_result_with_oracle() -> None:
    status, vstatus, _code, _output, _evidence = verify_finish(
        answer="99",
        unsupported=False,
        observations=[{"ok": True, "output": {"value": 4}}],
        artifacts=[],
        artifacts_ok=None,
        acceptance=AnswerAcceptance(number=4),
    )
    assert status is TerminalStatus.COMPLETED
    assert vstatus is VerificationStatus.INSUFFICIENT_EVIDENCE


def test_fabricated_evidence_not_grounded() -> None:
    _status, vstatus, _code, _output, evidence = verify_finish(
        answer="4",
        unsupported=False,
        observations=[],
        artifacts=[],
        artifacts_ok=None,
        acceptance=AnswerAcceptance(number=4),
    )
    assert vstatus is not VerificationStatus.VERIFIED
    assert any(
        item.get("kind") == "evidence_grounded" and item.get("ok") is False for item in evidence
    )


def test_incomplete_objective_missing_answer() -> None:
    status, vstatus, code, _output, _evidence = verify_finish(
        answer="  ",
        unsupported=False,
        observations=[{"ok": True, "output": {"value": 4}}],
        artifacts=[],
        artifacts_ok=None,
        acceptance=AnswerAcceptance(number=4),
    )
    assert status is TerminalStatus.FAILED
    assert vstatus is VerificationStatus.INSUFFICIENT_EVIDENCE
    assert code == "insufficient_evidence"


def test_correct_answer_two_trajectories() -> None:
    first = verify_finish(
        answer="119",
        unsupported=False,
        observations=[{"ok": True, "output": {"value": 119}}],
        artifacts=[],
        artifacts_ok=None,
        acceptance=AnswerAcceptance(number=119),
    )
    second = verify_finish(
        answer="119",
        unsupported=False,
        observations=[
            {"ok": True, "output": {"data": [{"qty": 3, "unit_price": 17}]}},
            {"ok": True, "output": {"value": 119.0}},
        ],
        artifacts=[],
        artifacts_ok=None,
        acceptance=AnswerAcceptance(number=119),
    )
    assert first[0] is TerminalStatus.SUCCEEDED
    assert second[0] is TerminalStatus.SUCCEEDED
    assert first[1] is VerificationStatus.VERIFIED
    assert second[1] is VerificationStatus.VERIFIED


def test_registered_grader_is_trusted_oracle() -> None:
    def grader(ctx: VerificationContext) -> GraderVerdict:
        return GraderVerdict(objective_correct=ctx.answer == "ok", evidence_grounded=True)

    register_grader("unit_ok", grader)
    try:
        status, vstatus, _code, _output, _evidence = verify_finish(
            answer="ok",
            unsupported=False,
            observations=[{"ok": True, "output": {"value": "ok"}}],
            artifacts=[],
            artifacts_ok=None,
            grader_id="unit_ok",
        )
        assert status is TerminalStatus.SUCCEEDED
        assert vstatus is VerificationStatus.VERIFIED
    finally:
        unregister_grader("unit_ok")


def test_succeeded_requires_verified_status() -> None:
    now = utcnow()
    with pytest.raises(ValidationError):
        MissionResult(
            run_id="abcdefgh",
            status=TerminalStatus.SUCCEEDED,
            steps_executed=1,
            started_at=now,
            completed_at=now,
            duration_ms=1,
            dry_run=False,
            verification_status=VerificationStatus.UNVERIFIED,
        )


def test_browser_finish_requires_browser_tool_evidence() -> None:
    status, vstatus, code, output, evidence = verify_finish(
        answer="Northwind-42",
        unsupported=False,
        observations=[
            {
                "tool_id": "browser_observe",
                "ok": True,
                "action_id": "act-0000",
                "output": {"title": "Fixture Home"},
            }
        ],
        artifacts=[],
        artifacts_ok=None,
        disposition="answer_produced",
        require_browser_evidence=True,
    )
    assert status is TerminalStatus.FAILED
    assert vstatus is VerificationStatus.INSUFFICIENT_EVIDENCE
    assert code == "insufficient_evidence"
    assert any(
        item.get("kind") == "browser_evidence" and item.get("ok") is False for item in evidence
    )
    assert "answer" not in output or output.get("message")


def test_agent_does_not_succeed_on_bare_finish() -> None:
    result = run_mission(
        MissionRequest(objective="hello", dry_run=False),
        MemorySink(),
        provider=ScriptedProvider(
            [
                ModelCompletion(
                    kind="finish",
                    provider="scripted",
                    model_id="scripted",
                    answer="sure",
                )
            ]
        ),
    )
    assert result.status is TerminalStatus.COMPLETED
    assert result.verification_status is VerificationStatus.UNVERIFIABLE
