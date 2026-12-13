from __future__ import annotations

import pytest
from pydantic import ValidationError

from virtual_insanity.core.contracts import (
    ExecutionMode,
    MissionRequest,
    MissionResult,
    OutputContract,
    TerminalStatus,
    parse_mission_request,
    utcnow,
)
from virtual_insanity.core.errors import MissionValidationError


def test_valid_request_generates_run_id() -> None:
    first = MissionRequest(objective="Hello World")
    second = MissionRequest(objective="Hello World")
    assert first.run_id is not None
    assert second.run_id is not None
    assert first.run_id != second.run_id


def test_empty_objective_rejected() -> None:
    with pytest.raises(ValidationError):
        MissionRequest(objective="   ")


def test_parse_wraps_validation_errors() -> None:
    with pytest.raises(MissionValidationError):
        parse_mission_request({"objective": ""})


def test_invalid_run_id_rejected() -> None:
    with pytest.raises(ValidationError):
        MissionRequest(objective="ok", run_id="bad")


def test_invalid_execution_mode_rejected() -> None:
    with pytest.raises(ValidationError):
        MissionRequest(objective="ok", execution_mode="telepathy")  # type: ignore[arg-type]


def test_known_execution_modes_are_stable() -> None:
    request = MissionRequest(objective="ok", execution_mode=ExecutionMode.BROWSER)
    assert request.execution_mode == "browser"


def test_budget_too_high_rejected() -> None:
    with pytest.raises(ValidationError):
        MissionRequest(objective="ok", max_steps=10_000)
    with pytest.raises(ValidationError):
        MissionRequest(objective="ok", timeout_seconds=0)


def test_unsafe_metadata_rejected() -> None:
    with pytest.raises(ValidationError):
        MissionRequest(objective="ok", metadata={"api_key": "secret"})
    with pytest.raises(ValidationError):
        MissionRequest(objective="ok", metadata={"label": "sk-test-value"})


def test_safe_metadata_accepted() -> None:
    request = MissionRequest(objective="ok", metadata={"source": "unit", "label": "smoke"})
    assert request.metadata["source"] == "unit"


def test_output_schema_rejects_expected_values_as_field_names() -> None:
    with pytest.raises(ValidationError):
        OutputContract(kind="object", fields=["350"])
    request = MissionRequest(
        objective="ok",
        output_schema=OutputContract(kind="number"),
    )
    assert request.output_schema is not None
    assert request.output_schema.kind == "number"


def test_dry_run_result_cannot_claim_success() -> None:
    now = utcnow()
    with pytest.raises(ValidationError):
        MissionResult(
            run_id="abcdefgh",
            status=TerminalStatus.SUCCEEDED,
            steps_executed=1,
            started_at=now,
            completed_at=now,
            duration_ms=1,
            dry_run=True,
        )
