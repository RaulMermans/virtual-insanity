"""Security, profile-bypass, isolation, and privacy tests for the restricted SDK."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from virtual_insanity import (
    AnswerAcceptance,
    ExecutionMode,
    MissionRequest,
    RecoveryAction,
    TerminalStatus,
    VerificationStatus,
    VirtualInsanity,
    WorkspaceError,
)
from virtual_insanity.execution.policy import ExecutionPolicy
from virtual_insanity.models.base import ModelCompletion, ModelRequest
from virtual_insanity.models.scripted import ScriptedProvider


@pytest.mark.security
@pytest.mark.parametrize(
    ("profile", "request_kwargs", "expected_code"),
    [
        # 1. Visual desktop rejected in restricted-preview
        (
            "restricted-preview",
            {"enable_visual": True, "visual_apps": ["mousepad"]},
            "profile_restriction",
        ),
        # 2. visual_only rejected in restricted-preview
        (
            "restricted-preview",
            {"visual_only": True, "visual_apps": ["mousepad"]},
            "profile_restriction",
        ),
        # 3. desktop_transfer rejected in restricted-preview
        (
            "restricted-preview",
            {"desktop_transfer": True},
            "desktop_transfer_disabled",
        ),
        # 4. desktop_transfer rejected in experimental-visual
        (
            "experimental-visual",
            {"enable_visual": True, "desktop_transfer": True, "visual_apps": ["mousepad"]},
            "desktop_transfer_disabled",
        ),
        # 5. Desktop round-trip acceptance contract rejected in experimental-visual
        (
            "experimental-visual",
            {
                "enable_visual": True,
                "visual_apps": ["mousepad"],
                "acceptance": AnswerAcceptance(require_desktop_export=True),
            },
            "desktop_transfer_disabled",
        ),
        # 6. Research/open-internet retrieval rejected in restricted-preview
        (
            "restricted-preview",
            {"enable_research": True},
            "profile_restriction",
        ),
        # 7. Research rejected via required_capabilities
        (
            "restricted-preview",
            {"required_capabilities": ["research"]},
            "profile_restriction",
        ),
        # 8. Unrestricted browser without fixture_root rejected in restricted-preview
        (
            "restricted-preview",
            {"enable_browser": True},
            "profile_restriction",
        ),
        # 9. Mixed visual+programmatic workflow rejected in experimental-visual (input_paths)
        (
            "experimental-visual",
            {
                "enable_visual": True,
                "visual_apps": ["mousepad"],
                "input_paths": ["./data.csv"],
            },
            "profile_restriction",
        ),
        # 10. Mixed visual+programmatic rejected via allowed_modalities in experimental-visual
        (
            "experimental-visual",
            {
                "enable_visual": True,
                "visual_apps": ["mousepad"],
                "allowed_modalities": [ExecutionMode.PROGRAMMATIC, ExecutionMode.VISUAL],
            },
            "profile_restriction",
        ),
        # 11. Browser rejected in experimental-visual
        (
            "experimental-visual",
            {"enable_browser": True, "fixture_root": "/tmp/fixture"},
            "profile_restriction",
        ),
        # 12. Unrestricted natural-language desktop mission without target rejected
        (
            "experimental-visual",
            {"enable_visual": True},
            "profile_restriction",
        ),
        # 13. Conflicting execution_mode=VISUAL in restricted-preview
        (
            "restricted-preview",
            {"execution_mode": ExecutionMode.VISUAL},
            "profile_restriction",
        ),
        # 14. Conflicting allowed_modalities=[VISUAL] in restricted-preview
        (
            "restricted-preview",
            {"allowed_modalities": [ExecutionMode.VISUAL]},
            "profile_restriction",
        ),
    ],
)
def test_unsupported_capabilities_and_bypass_attempts_rejected(
    tmp_path: Path,
    profile: str,
    request_kwargs: dict[str, object],
    expected_code: str,
) -> None:
    engine = VirtualInsanity(profile=profile, data_dir=tmp_path)
    req = MissionRequest(objective="Test restricted mission", dry_run=False, **request_kwargs)  # type: ignore[arg-type]
    result = engine.run(req)
    assert result.status is TerminalStatus.REJECTED
    assert result.verification_status is VerificationStatus.UNSUPPORTED
    assert result.verified is False
    assert result.error is not None
    assert result.error.code == expected_code
    assert result.recovery_action is RecoveryAction.REQUEST_CAPABILITY_OPT_IN


@pytest.mark.security
def test_permissive_policy_override_cannot_widen_sdk_profile(tmp_path: Path) -> None:
    """Even a maximally permissive custom ExecutionPolicy cannot widen restricted-preview."""

    wide_policy = ExecutionPolicy(
        version=1,
        default_authority="read_only",
        allow_external_side_effects=True,
        allow_non_dry_run=True,
        allow_workspace_write=True,
        allow_browser=True,
        allow_research=True,
        allow_visual=True,
        allow_desktop_interaction=True,
        allow_desktop_transfer=True,
        supported_modalities=[
            ExecutionMode.PROGRAMMATIC,
            ExecutionMode.BROWSER,
            ExecutionMode.VISUAL,
        ],
        supported_tools=[
            "calculator",
            "web_search",
            "desktop_observe",
            "desktop_import_file",
            "desktop_export_file",
            "python_execute",
        ],
    )
    engine = VirtualInsanity(
        profile="restricted-preview",
        policy=wide_policy,
        data_dir=tmp_path,
    )
    eff = engine.effective_policy
    assert eff.allow_external_side_effects is False
    assert eff.allow_research is False
    assert eff.allow_visual is False
    assert eff.allow_desktop_interaction is False
    assert eff.allow_desktop_transfer is False
    assert ExecutionMode.VISUAL not in eff.supported_modalities
    assert "web_search" not in eff.supported_tools
    assert "desktop_observe" not in eff.supported_tools
    assert "desktop_import_file" not in eff.supported_tools
    assert "python_execute" not in eff.supported_tools


@pytest.mark.security
def test_sdk_disables_runtime_evaluator_during_execution(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("VI_RUNTIME_EVALUATOR", "1")
    observed_env: list[str | None] = []

    class InspectingProvider(ScriptedProvider):
        def complete(self, request: ModelRequest) -> ModelCompletion:
            observed_env.append(os.environ.get("VI_RUNTIME_EVALUATOR"))
            return super().complete(request)

    provider = InspectingProvider(
        [
            ModelCompletion(
                kind="tool",
                provider="scripted",
                model_id="scripted",
                tool_id="calculator",
                arguments={"expression": "3 * 7"},
            ),
            ModelCompletion(
                kind="finish",
                provider="scripted",
                model_id="scripted",
                disposition="answer_produced",
                answer="21",
            ),
        ]
    )
    engine = VirtualInsanity(
        profile="restricted-preview",
        provider=provider,
        data_dir=tmp_path,
    )
    result = engine.run(
        MissionRequest(
            objective="Compute 3 * 7",
            dry_run=False,
            acceptance=AnswerAcceptance(number=21.0),
        )
    )
    assert result.verified is True
    assert observed_env and all(val == "0" for val in observed_env)
    # Restores caller environment after run
    assert os.environ.get("VI_RUNTIME_EVALUATOR") == "1"


@pytest.mark.security
def test_artifact_retrieval_enforces_workspace_containment_and_blocks_inputs(
    tmp_path: Path,
) -> None:
    secret_input = tmp_path / "secret_input.txt"
    secret_input.write_text("TOP_SECRET_INPUT_VALUE", encoding="utf-8")

    provider = ScriptedProvider(
        [
            ModelCompletion(
                kind="tool",
                provider="scripted",
                model_id="scripted",
                tool_id="artifact_write",
                arguments={
                    "relative_path": "public.txt",
                    "content": "clean output",
                    "content_type": "text/plain",
                },
            ),
            ModelCompletion(
                kind="finish",
                provider="scripted",
                model_id="scripted",
                disposition="objective_completed",
                answer="wrote public.txt",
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
            objective="Write public.txt",
            dry_run=False,
            input_paths=[str(secret_input)],
            workspace_write=True,
        )
    )
    # Cannot read input files or traverse paths via read_artifact
    with pytest.raises(WorkspaceError):
        engine.read_artifact(result, "in-001")
    with pytest.raises(WorkspaceError):
        engine.read_artifact(result, "../inputs/in-001.txt")
    with pytest.raises(WorkspaceError):
        engine.read_artifact("../escape", "public.txt")

    # Tampered artifact is detected by sha256 verification
    artifact_file = engine.data_dir / "workspaces" / result.run_id / "artifacts" / "public.txt"
    artifact_file.write_text("tampered content", encoding="utf-8")
    tampered = engine.read_artifact(result, "public.txt")
    assert tampered.verified_sha256 is False


@pytest.mark.security
def test_telemetry_redacts_objectives_secrets_and_host_paths(tmp_path: Path) -> None:
    secret_marker = "sk-SUPERSECRET123456"
    provider = ScriptedProvider(
        [
            ModelCompletion(
                kind="tool",
                provider="scripted",
                model_id="scripted",
                tool_id="calculator",
                arguments={"expression": "10 + 5"},
            ),
            ModelCompletion(
                kind="finish",
                provider="scripted",
                model_id="scripted",
                disposition="answer_produced",
                answer="15",
            ),
        ]
    )
    engine = VirtualInsanity(
        profile="restricted-preview",
        provider=provider,
        data_dir=tmp_path / "private_user_dir",
    )
    result = engine.run(
        MissionRequest(
            objective=f"Compute 10 + 5 with sensitive note {secret_marker}",
            dry_run=False,
        )
    )
    telemetry = engine.telemetry(result, include_events=True)
    serialized = telemetry.model_dump_json()
    assert secret_marker not in serialized
    assert "private_user_dir" not in serialized
    assert "sensitive note" not in serialized
    assert telemetry.trace_ref == f"trace:{result.run_id}"
