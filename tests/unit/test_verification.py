from __future__ import annotations

import pytest
from pydantic import ValidationError

from virtual_insanity.core.contracts import (
    MissionRequest,
    MissionResult,
    TerminalStatus,
    VerificationStatus,
    utcnow,
)
from virtual_insanity.core.graph import run_mission
from virtual_insanity.core.verification import verify_finish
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
