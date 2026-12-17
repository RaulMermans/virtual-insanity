"""Deterministic tests for Sprint 6.2 completion, recovery, GUI, transfer, and analytics."""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path
from typing import Any

import pytest
from evals.analytics import build_analytics_dataset
from evals.trajectory import trajectory_metrics

from virtual_insanity.core import agent
from virtual_insanity.core.capabilities import CapabilityManifest, CapabilityState
from virtual_insanity.core.contracts import (
    AnswerAcceptance,
    MissionRequest,
    TerminalStatus,
    VerificationStatus,
)
from virtual_insanity.core.errors import InvalidModelResponseError, ToolError
from virtual_insanity.core.graph import run_mission
from virtual_insanity.core.verification import (
    evaluate_runtime_intervention,
    try_runtime_owned_completion,
)
from virtual_insanity.core.working_state import derive_working_state
from virtual_insanity.desktop.session import DesktopSession
from virtual_insanity.models.base import ModelCompletion, ModelProviderDescriptor, ModelRequest
from virtual_insanity.observability.events import EventType
from virtual_insanity.observability.local_sink import MemorySink
from virtual_insanity.workspace import create_workspace, write_artifact


def _manifest(
    *, prog: bool = True, browser: bool = False, visual: bool = False
) -> CapabilityManifest:
    ready = CapabilityState(available=True, enabled=True, authorized=True)
    off = CapabilityState(available=True, enabled=False, authorized=True)
    return CapabilityManifest(
        programmatic=ready if prog else off,
        browser=ready if browser else off,
        visual=ready if visual else off,
        research=off,
        isolation_configured=True,
    )


class _SequenceProvider:
    """Deterministic provider that records prompt_role and can raise InvalidModelResponseError."""

    def __init__(self, steps: list[ModelCompletion | Exception]) -> None:
        self._steps = list(steps)
        self.requests: list[ModelRequest] = []

    def describe(self) -> ModelProviderDescriptor:
        return ModelProviderDescriptor(
            configured=True,
            reachable=True,
            operational=True,
            provider="scripted",
            model_id="scripted-s62",
            live_inference_supported=True,
            capabilities=("structured_actions",),
        )

    def complete(self, request: ModelRequest) -> ModelCompletion:
        self.requests.append(request)
        if not self._steps:
            raise InvalidModelResponseError("no more scripted steps")
        item = self._steps.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def test_runtime_owned_completion_on_missing_finish_with_trusted_acceptance(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("VI_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(agent, "build_manifest", lambda request, policy: _manifest())
    provider = _SequenceProvider(
        [
            ModelCompletion(
                kind="tool",
                provider="scripted",
                model_id="scripted-s62",
                tool_id="calculator",
                arguments={"expression": "17 * 34"},
            ),
            ModelCompletion(
                kind="tool",
                provider="scripted",
                model_id="scripted-s62",
                tool_id="artifact_write",
                arguments={
                    "relative_path": "report.txt",
                    "content": "Total is 578. Token VI-62.",
                    "content_type": "text/plain",
                },
            ),
            # Simulate dropped native finish tool call (plain text reply).
            InvalidModelResponseError("native tool response had no tool call"),
        ]
    )
    sink = MemorySink()
    result = run_mission(
        MissionRequest(
            objective="Calculate 17*34 and write report.txt with 578 and VI-62.",
            dry_run=False,
            workspace_write=True,
            max_steps=8,
            acceptance=AnswerAcceptance(
                number=578,
                required_artifact_name="report.txt",
                required_artifact_contains=["578", "VI-62"],
            ),
        ),
        sink,
        provider=provider,
    )
    assert result.status is TerminalStatus.SUCCEEDED
    assert result.verification_status is VerificationStatus.VERIFIED
    assert result.output.get("answer") == "578"
    assert result.output.get("completion_authority") == "runtime_owned"
    # Zero extra repair calls and zero replayed mutating actions!
    assert len(provider.requests) == 3
    tool_starts = [e for e in sink.events if e.event_type is EventType.TOOL_STARTED]
    assert len(tool_starts) == 2
    traj = trajectory_metrics(sink.events, result_error=None)
    assert traj["runtime_owned_completion"] is True


def test_runtime_owned_completion_rejects_open_ended_and_negative_false_positives(
    tmp_path: Path,
) -> None:
    ws = create_workspace("neg-fp-check", tmp_path, [])
    art = write_artifact(
        ws, "mission-report.txt", b"Wrong content without token", content_type="text/plain"
    )
    artifacts = [
        {
            "artifact_id": art.file_id,
            "relative_path": art.relative_path,
            "content_type": art.content_type,
            "size_bytes": art.size_bytes,
            "sha256": art.sha256,
        }
    ]
    base_obs = [
        {"tool_id": "calculator", "ok": True, "action_id": "act-0001", "output": {"result": 445}},
    ]

    # 1. Open-ended (no acceptance or grader_id) -> MUST reject.
    assert (
        try_runtime_owned_completion(
            observations=base_obs,
            artifacts=[],
            artifacts_ok=None,
            workspace=ws,
            acceptance=None,
            grader_id=None,
        )
        is None
    )

    # 2. Artifact exists and checksum OK, but semantic content fails required terms -> MUST reject.
    assert (
        try_runtime_owned_completion(
            observations=base_obs,
            artifacts=artifacts,
            artifacts_ok=True,
            workspace=ws,
            acceptance=AnswerAcceptance(
                number=445,
                required_artifact_name="mission-report.txt",
                required_artifact_contains=["445", "VI-RT-61"],
            ),
        )
        is None
    )

    # 3. Open modal dialog -> MUST reject even if numeric answer is in observations.
    dialog_obs = [
        *base_obs,
        {
            "tool_id": "desktop_click",
            "ok": True,
            "action_id": "act-0002",
            "output": {
                "active_app": "editor",
                "in_file_dialog": True,
                "scene": {"dialog": "Save As"},
            },
        },
    ]
    assert (
        try_runtime_owned_completion(
            observations=dialog_obs,
            artifacts=[],
            artifacts_ok=None,
            workspace=ws,
            acceptance=AnswerAcceptance(number=445, require_visual_interaction=True),
            required_capabilities={"visual"},
        )
        is None
    )

    # 4. Unconfirmed typing -> MUST reject.
    unconfirmed_obs = [
        *base_obs,
        {
            "tool_id": "desktop_type",
            "ok": True,
            "action_id": "act-0002",
            "arguments": {"text": "Mesa-27"},
            "output": {
                "action_outcome": "uncertain",
                "screen_changed": False,
                "scene": {"dialog": None},
            },
        },
    ]
    assert (
        try_runtime_owned_completion(
            observations=unconfirmed_obs,
            artifacts=[],
            artifacts_ok=None,
            workspace=ws,
            acceptance=AnswerAcceptance(number=445, require_visual_interaction=True),
            required_capabilities={"visual"},
        )
        is None
    )

    # 5. Missing desktop export when required -> MUST reject.
    assert (
        try_runtime_owned_completion(
            observations=[
                *base_obs,
                {
                    "tool_id": "desktop_click",
                    "ok": True,
                    "action_id": "act-0002",
                    "output": {"action_outcome": "confirmed", "screen_changed": True},
                },
            ],
            artifacts=[],
            artifacts_ok=None,
            workspace=ws,
            acceptance=AnswerAcceptance(number=445, require_desktop_export=True),
            required_capabilities={"visual"},
        )
        is None
    )

    # 6. Pending authorization failure -> MUST reject.
    assert (
        try_runtime_owned_completion(
            observations=base_obs,
            artifacts=[],
            artifacts_ok=None,
            workspace=ws,
            acceptance=AnswerAcceptance(number=445),
            last_error_class="authorization_error",
        )
        is None
    )


def test_bounded_protocol_repair_recovers_missing_finish_without_replaying_tools(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("VI_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(agent, "build_manifest", lambda request, policy: _manifest())
    err = InvalidModelResponseError("native tool response had no tool call")
    err.raw_excerpt = "The answer is 578."  # type: ignore[attr-defined]
    provider = _SequenceProvider(
        [
            ModelCompletion(
                kind="tool",
                provider="scripted",
                model_id="scripted-s62",
                tool_id="calculator",
                arguments={"expression": "17 * 34"},
            ),
            err,
            ModelCompletion(
                kind="finish",
                provider="scripted",
                model_id="scripted-s62",
                answer="578",
                disposition="answer_produced",
            ),
        ]
    )
    sink = MemorySink()
    result = run_mission(
        MissionRequest(objective="Calculate 17*34.", dry_run=False, max_steps=8),
        sink,
        provider=provider,
    )
    assert result.status is TerminalStatus.COMPLETED
    assert result.output.get("answer") == "578"
    assert result.output.get("completion_authority") == "model_proposed"
    # Verify repair role was used on call #3 and calculator was NOT replayed.
    assert [req.prompt_role for req in provider.requests] == ["act", "act", "repair"]
    tool_starts = [e for e in sink.events if e.event_type is EventType.TOOL_STARTED]
    assert len(tool_starts) == 1
    traj = trajectory_metrics(sink.events, result_error=None)
    assert traj["termination_protocol_failures"] == 1
    assert traj["protocol_repairs_succeeded"] == 1


def test_bounded_protocol_repair_stops_at_recovery_limit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("VI_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(agent, "build_manifest", lambda request, policy: _manifest())
    provider = _SequenceProvider(
        [
            InvalidModelResponseError("no tool call 1"),
            InvalidModelResponseError("no tool call 2"),
            InvalidModelResponseError("no tool call 3"),
            InvalidModelResponseError("should never be reached"),
        ]
    )
    sink = MemorySink()
    result = run_mission(
        MissionRequest(objective="Calculate 2+2.", dry_run=False, max_steps=10),
        sink,
        provider=provider,
    )
    assert result.status is TerminalStatus.FAILED
    assert result.error is not None and result.error.code == "recovery_exhausted"
    assert len(provider.requests) == 3


def test_desktop_x11_window_title_detects_save_dialog_even_when_vision_omits_it() -> None:
    session = DesktopSession()
    session.active_app = "editor"
    session.current_observation_id = "obs-0001"
    session.observations["obs-0001"] = {
        "observation_id": "obs-0001",
        "sha256": "aaa",
        "window_title": "Save As",
        "scene": {"dialog": None, "visible_text": ["mission-report.txt"], "controls": []},
    }
    with pytest.raises(ToolError) as exc_info:
        session.type_text("VI-S62-TOKEN south pier")
    assert exc_info.value.code == "wrong_field_context"


def test_grounded_click_no_pixel_delta_is_attempted_and_tracked_in_working_state() -> None:
    ws_state = derive_working_state(
        [
            {
                "tool_id": "desktop_click",
                "ok": True,
                "action_id": "act-0001",
                "output": {
                    "observation_id": "obs-0002",
                    "active_app": "fixture",
                    "window_title": "VI Desktop Fixture",
                    "clicked_label": "Confirm",
                    "action_outcome": "attempted",
                    "screen_changed": False,
                    "scene": {"dialog": None},
                },
            }
        ],
        remaining_steps=5,
        remaining_tool_calls=5,
    )
    desk = ws_state["desktop"]
    assert desk is not None
    assert desk["clicked_labels"] == ["Confirm"]
    assert desk["window_title"] == "VI Desktop Fixture"


def test_structured_runtime_intervention_communicates_all_required_fields() -> None:
    interv = evaluate_runtime_intervention(
        disposition="answer_produced",
        unsupported=False,
        observations=[
            {
                "tool_id": "desktop_click",
                "ok": True,
                "output": {
                    "observation_id": "obs-0001",
                    "clicked_label": "Accept",
                    "action_outcome": "confirmed",
                    "screen_changed": True,
                },
            },
            {
                "tool_id": "desktop_type",
                "ok": True,
                "arguments": {"text": "Mesa-27"},
                "output": {
                    "observation_id": "obs-0002",
                    "action_outcome": "uncertain",
                    "screen_changed": False,
                    "scene": {"dialog": None},
                },
            },
        ],
        artifacts=[],
        required_capabilities={"visual"},
    )
    assert interv is not None
    assert interv.code == "unconfirmed_text_entry"
    assert interv.safe_to_continue is True
    assert "obs-0002" in interv.supporting_observation
    assert "reobserve_and_focus_input" in interv.corrective_action_category
    assert "desktop_click('Accept')" in interv.do_not_repeat
    guidance = interv.to_guidance()
    assert "Do NOT repeat completed actions" in guidance


def test_duplicate_desktop_export_blocked_while_modified_export_allowed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = DesktopSession()
    session.container = "vi-desk-fake"
    payload = b"Total revenue for 2024 is 445. Token VI-RT-61."
    updated = b"Total revenue for 2024 is 445. Token VI-RT-61. Updated."
    calls = [payload, payload, updated]

    def fake_exec(inner: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        data = calls.pop(0)
        return subprocess.CompletedProcess(inner, 0, stdout=data, stderr=b"")

    monkeypatch.setattr(session, "_exec", fake_exec)
    raw1, prov1 = session.export_file(source_name="mission-report.txt", mission_id="m1")
    assert raw1 == payload
    assert prov1["sha256"] == hashlib.sha256(payload).hexdigest()

    with pytest.raises(ToolError) as dup_exc:
        session.export_file(source_name="mission-report.txt", mission_id="m1")
    assert dup_exc.value.code == "duplicate_desktop_action"

    raw2, prov2 = session.export_file(source_name="mission-report.txt", mission_id="m1")
    assert raw2 == updated
    assert prov2["sha256"] == hashlib.sha256(updated).hexdigest()


def test_sprint62_analytics_computes_reliability_metrics() -> None:
    report: dict[str, Any] = {
        "benchmark_version": "competence-v1-r4",
        "baseline": "adaptive",
        "runtime_evaluator_enabled": True,
        "models": [
            {
                "model_id": "qwen3-coder:30b",
                "tasks": [
                    {
                        "id": "t1",
                        "run_id": "r1",
                        "status": "succeeded",
                        "verification": "verified",
                        "graded_ok": True,
                        "semantic_ok": True,
                        "artifact_correct": True,
                        "latency_s": 12.0,
                        "trajectory": {
                            "executed_modalities": ["visual"],
                            "recommended_modality": "visual",
                            "routing_matched_recommendation": True,
                            "runtime_interventions": 1,
                            "runtime_intervention_reasons": ["unconfirmed_text_entry"],
                            "termination_protocol_failures": 1,
                            "protocol_repairs_succeeded": 1,
                            "runtime_owned_completion": True,
                            "duplicate_actions_prevented": 2,
                            "recovery_attempts": 1,
                        },
                    },
                    {
                        "id": "t2",
                        "run_id": "r2",
                        "status": "failed",
                        "verification": "unverified",
                        "graded_ok": False,
                        "semantic_ok": False,
                        "artifact_correct": False,
                        "latency_s": 20.0,
                        "trajectory": {
                            "executed_modalities": ["visual"],
                            "recommended_modality": "visual",
                            "routing_matched_recommendation": True,
                            "runtime_interventions": 1,
                            "runtime_intervention_reasons": ["dialog_still_open"],
                            "termination_protocol_failures": 0,
                            "protocol_repairs_succeeded": 0,
                            "runtime_owned_completion": False,
                            "duplicate_actions_prevented": 0,
                            "recovery_attempts": 3,
                        },
                    },
                ],
            }
        ],
    }
    ds = build_analytics_dataset(report)
    assert ds["objective_execution_success_rate"] == 0.5
    assert ds["termination_protocol_failure_rate"] == 0.5
    assert ds["malformed_response_recovery_rate"] == 1.0
    assert ds["runtime_owned_completion_rate"] == 0.5
    assert ds["runtime_owned_completion_accuracy"] == 1.0
    assert ds["false_positive_verified_completion_rate"] == 0.0
    assert ds["duplicate_action_prevention"] == 2
    assert ds["recovery_attempts_per_successful_mission"] == 1.0
    assert ds["runtime_evaluator_interventions"]["interventions_corrected"] == 1
    assert ds["runtime_evaluator_interventions"]["interventions_failed"] == 1
    assert ds["runtime_evaluator_interventions"]["intervention_success_rate"] == 0.5
