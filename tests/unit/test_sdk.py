"""Unit and integration tests for the restricted experimental public SDK."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

import virtual_insanity
from virtual_insanity import (
    AnswerAcceptance,
    CompletionAuthority,
    ExecutionMode,
    MissionRequest,
    RecoveryAction,
    SDKProfileName,
    TerminalStatus,
    UnsupportedExecutionError,
    VerificationStatus,
    VirtualInsanity,
    __version__,
)
from virtual_insanity.cli import app
from virtual_insanity.models.base import ModelCompletion
from virtual_insanity.models.scripted import ScriptedProvider


def test_public_imports_and_version() -> None:
    assert __version__ == "0.6.0a1"
    for symbol in (
        "VirtualInsanity",
        "MissionRequest",
        "MissionResult",
        "SDKMissionResult",
        "AnswerAcceptance",
        "CapabilityManifest",
        "CapabilityReport",
        "RunTelemetry",
        "SDKProfileName",
        "TerminalStatus",
        "VerificationStatus",
        "CompletionAuthority",
        "RecoveryAction",
    ):
        assert hasattr(virtual_insanity, symbol)


def test_import_has_no_execution_side_effects() -> None:
    """Importing the SDK in a clean subprocess must not import Playwright or launch workers."""

    code = (
        "import sys; "
        "import virtual_insanity as vi; "
        "assert 'playwright' not in sys.modules, 'playwright imported on SDK import'; "
        "engine = vi.VirtualInsanity(profile='restricted-preview'); "
        "assert engine.profile.name.value == 'restricted-preview'; "
        "print('CLEAN_IMPORT_OK')"
    )
    completed = subprocess.run(
        [sys.executable, "-c", code],
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "CLEAN_IMPORT_OK" in completed.stdout


def test_capabilities_inspection_without_worker_startup(tmp_path: Path) -> None:
    engine = VirtualInsanity(profile="restricted-preview", data_dir=tmp_path)
    report = engine.capabilities()
    assert report.profile is SDKProfileName.RESTRICTED_PREVIEW
    assert report.experimental is False
    assert report.version == __version__
    assert ExecutionMode.PROGRAMMATIC in report.supported_modalities
    assert ExecutionMode.BROWSER in report.supported_modalities
    assert ExecutionMode.VISUAL not in report.supported_modalities
    assert report.manifest.visual.authorized is False
    assert report.manifest.research.authorized is False
    assert "desktop_artifact_roundtrip" in report.disabled_capabilities
    assert "autonomous_evaluator_recovery" in report.disabled_capabilities


def test_dry_run_and_telemetry_access(tmp_path: Path) -> None:
    engine = VirtualInsanity(profile="restricted-preview", data_dir=tmp_path)
    result = engine.run(MissionRequest(objective="Smoke check dry run", dry_run=True))
    assert result.status is TerminalStatus.DRY_RUN_COMPLETED
    assert result.verified is False
    assert result.dry_run is True
    assert result.trace_ref == f"trace:{result.run_id}"
    assert result.recovery_action is RecoveryAction.NONE

    telemetry = engine.telemetry(result)
    assert telemetry.run_id == result.run_id
    assert telemetry.trace_ref == result.trace_ref
    assert telemetry.event_count > 0
    assert result.run_id in engine.list_runs()


def test_scripted_programmatic_verified_and_artifact_retrieval(tmp_path: Path) -> None:
    csv_path = tmp_path / "sales.csv"
    csv_path.write_text("year,revenue\n2024,100\n2024,250\n", encoding="utf-8")

    provider = ScriptedProvider(
        [
            ModelCompletion(
                kind="tool",
                provider="scripted",
                model_id="scripted",
                tool_id="workspace_list",
                arguments={},
            ),
            ModelCompletion(
                kind="tool",
                provider="scripted",
                model_id="scripted",
                tool_id="csv_query",
                arguments={
                    "file_id": "in-001",
                    "aggregate": {"fn": "sum", "column": "revenue"},
                },
            ),
            ModelCompletion(
                kind="tool",
                provider="scripted",
                model_id="scripted",
                tool_id="artifact_write",
                arguments={
                    "relative_path": "report.txt",
                    "content": "Total 2024 revenue: 350",
                    "content_type": "text/plain",
                },
            ),
            ModelCompletion(
                kind="finish",
                provider="scripted",
                model_id="scripted",
                disposition="answer_produced",
                answer="350",
            ),
        ]
    )
    engine = VirtualInsanity(
        profile="restricted-preview",
        provider=provider,
        data_dir=tmp_path / "data",
    )
    result = engine.run(
        MissionRequest(
            objective="Calculate total revenue and write report.txt",
            dry_run=False,
            input_paths=[str(csv_path)],
            workspace_write=True,
            acceptance=AnswerAcceptance(
                number=350.0,
                required_artifact_name="report.txt",
                required_artifact_contains=["350"],
            ),
            max_steps=8,
        )
    )
    assert result.status is TerminalStatus.SUCCEEDED
    assert result.verification_status is VerificationStatus.VERIFIED
    assert result.verified is True
    assert result.completion_authority in {
        CompletionAuthority.RUNTIME_OWNED,
        CompletionAuthority.MODEL_PROPOSED,
    }
    assert result.artifact_integrity is True
    assert len(result.artifacts) == 1
    assert "programmatic" in result.executed_modalities
    assert result.recovery_action is RecoveryAction.NONE

    listed = engine.artifacts(result)
    assert len(listed) == 1
    content = engine.read_artifact(result, listed[0].artifact_id)
    assert content.verified_sha256 is True
    assert "350" in content.as_text()

    telemetry = engine.telemetry(result)
    assert telemetry.authorization_denials == 0
    assert any(tc.tool_id == "csv_query" for tc in telemetry.tool_calls)
    assert any(tc.tool_id == "artifact_write" for tc in telemetry.tool_calls)


def test_wrong_answer_never_reports_false_positive_verified(tmp_path: Path) -> None:
    provider = ScriptedProvider(
        [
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
                disposition="answer_produced",
                answer="999",
            ),
        ]
    )
    engine = VirtualInsanity(
        profile="restricted-preview",
        provider=provider,
        data_dir=tmp_path / "data",
    )
    result = engine.run(
        MissionRequest(
            objective="Compute 2 + 2",
            dry_run=False,
            acceptance=AnswerAcceptance(number=4.0),
            max_steps=4,
        )
    )
    assert result.verified is False
    assert result.verification_status is not VerificationStatus.VERIFIED
    assert result.status is not TerminalStatus.SUCCEEDED


def test_missing_provider_produces_structured_blocked_result(tmp_path: Path) -> None:
    engine = VirtualInsanity(profile="restricted-preview", data_dir=tmp_path)
    result = engine.run(MissionRequest(objective="Compute 1 + 1", dry_run=False))
    assert result.status is TerminalStatus.BLOCKED
    assert result.verified is False
    assert result.error is not None
    assert result.error.code == "provider_required"
    assert result.recovery_action is RecoveryAction.FIX_INPUT_OR_CONTRACT


def test_validate_raises_on_profile_violation(tmp_path: Path) -> None:
    engine = VirtualInsanity(profile="restricted-preview", data_dir=tmp_path)
    with pytest.raises(UnsupportedExecutionError) as exc_info:
        engine.validate(
            MissionRequest(
                objective="Open desktop",
                dry_run=False,
                enable_visual=True,
                visual_apps=["mousepad"],
            )
        )
    assert exc_info.value.code == "profile_restriction"


def test_sdk_cli_profile_parity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VI_DATA_DIR", str(tmp_path))
    runner = CliRunner()

    # 1. Dry-run succeeds identically under restricted-preview
    cli_ok = runner.invoke(
        app,
        ["run", "Smoke test", "--dry-run", "--profile", "restricted-preview", "--json"],
    )
    assert cli_ok.exit_code == 0, cli_ok.output
    cli_payload = json.loads(cli_ok.output)
    assert cli_payload["status"] == "dry_run_completed"

    # 2. Visual request under restricted-preview is rejected by both CLI and SDK
    cli_rej = runner.invoke(
        app,
        [
            "run",
            "Desktop task",
            "--dry-run",
            "--enable-visual",
            "--profile",
            "restricted-preview",
            "--json",
        ],
    )
    assert cli_rej.exit_code == 1
    rej_payload = json.loads(cli_rej.output)
    assert rej_payload["ok"] is False
    assert rej_payload["code"] == "profile_restriction"

    engine = VirtualInsanity(profile="restricted-preview", data_dir=tmp_path)
    sdk_rej = engine.run(MissionRequest(objective="Desktop task", dry_run=True, enable_visual=True))
    assert sdk_rej.status is TerminalStatus.REJECTED
    assert sdk_rej.error is not None
    assert sdk_rej.error.code == rej_payload["code"]
