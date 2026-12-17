"""Deterministic tests for Sprint 6.1 routing, visual state, runtime eval, and analytics."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from evals.analytics import build_analytics_dataset, render_analytics_markdown
from evals.trajectory import trajectory_metrics

from virtual_insanity.core import agent
from virtual_insanity.core.capabilities import CapabilityManifest, CapabilityState
from virtual_insanity.core.contracts import (
    ExecutionMode,
    MissionRequest,
    OutputContract,
    TerminalStatus,
)
from virtual_insanity.core.errors import ToolError, UnsupportedExecutionError
from virtual_insanity.core.graph import run_mission
from virtual_insanity.core.routing import (
    MAX_ATTEMPTED_MODALITY_SWITCHES,
    RouteReason,
    decide_route,
    recommend_initial_modality,
)
from virtual_insanity.core.verification import evaluate_runtime_finish
from virtual_insanity.desktop.session import DesktopSession
from virtual_insanity.models.base import ModelCompletion
from virtual_insanity.models.scripted import ScriptedProvider
from virtual_insanity.observability.events import EventType
from virtual_insanity.observability.local_sink import MemorySink
from virtual_insanity.tools.registry import get_registry


def _manifest(
    *, prog: bool = True, browser: bool = True, visual: bool = True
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


def test_single_modality_first_recommendation() -> None:
    rec = recommend_initial_modality(manifest=_manifest(), required_capabilities=())
    assert rec.recommended_modality is ExecutionMode.PROGRAMMATIC
    assert rec.hybrid_expected is False

    rec_vis = recommend_initial_modality(manifest=_manifest(), required_capabilities=("visual",))
    assert rec_vis.recommended_modality is ExecutionMode.VISUAL
    assert rec_vis.hybrid_expected is False

    rec_hybrid = recommend_initial_modality(
        manifest=_manifest(), required_capabilities=("visual",), has_workspace_inputs=True
    )
    assert rec_hybrid.recommended_modality is ExecutionMode.PROGRAMMATIC
    assert rec_hybrid.hybrid_expected is True


def test_attempted_transition_budget_bounds_failed_switches() -> None:
    spec = get_registry()["browser_extract"]
    with pytest.raises(UnsupportedExecutionError, match="attempted modality-switch"):
        decide_route(
            spec,
            manifest=_manifest(),
            required_capabilities=(),
            previous_modality=ExecutionMode.PROGRAMMATIC,
            transitions=(),
            attempted_transitions=(ExecutionMode.BROWSER,) * MAX_ATTEMPTED_MODALITY_SWITCHES,
            remaining_tool_calls=5,
        )
    decision = decide_route(
        spec,
        manifest=_manifest(),
        required_capabilities=(),
        previous_modality=ExecutionMode.PROGRAMMATIC,
        transitions=(),
        remaining_tool_calls=5,
        last_error_class="tool_error",
    )
    assert decision.reason_code is RouteReason.RECOVERY_FALLBACK
    assert decision.transition_attempted is True


def test_desktop_duplicate_typing_and_save_dialog_guards(monkeypatch: pytest.MonkeyPatch) -> None:
    session = DesktopSession()
    session.active_app = "editor"
    session.current_observation_id = "obs-0001"
    session.observations["obs-0001"] = {
        "observation_id": "obs-0001",
        "sha256": "aaa",
        "scene": {"dialog": "Save As", "visible_text": ["Save As"], "controls": []},
    }
    with pytest.raises(ToolError) as exc_info:
        session.type_text("VI-S5-ORBIT north dock")
    assert exc_info.value.code == "wrong_field_context"

    # Now simulate confirmed typing in main document, then duplicate typing rejection.
    session.observations["obs-0001"]["scene"] = {
        "dialog": None,
        "visible_text": ["VI-REAL-17"],
        "controls": [],
    }
    session._typed_records.append(
        {
            "text": "VI-REAL-17",
            "target_kind": "document",
            "outcome": "confirmed",
            "screen_changed": True,
            "observation_id": "obs-0001",
        }
    )
    with pytest.raises(ToolError) as dup_exc:
        session.type_text("VI-REAL-17")
    assert dup_exc.value.code == "duplicate_desktop_action"

    # Uncertain typing must not be blindly repeated immediately.
    session._typed_records.append(
        {
            "text": "RETRY-TOKEN",
            "target_kind": "document",
            "outcome": "uncertain",
            "screen_changed": False,
            "observation_id": "obs-0001",
        }
    )
    session._last_mutating_action = "type"
    with pytest.raises(ToolError) as unc_exc:
        session.type_text("RETRY-TOKEN")
    assert unc_exc.value.code == "uncertain_desktop_action"


def test_runtime_evaluator_intervenes_and_recovers_missing_artifact_field(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("VI_RUNTIME_EVALUATOR", "1")
    monkeypatch.setenv("VI_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(
        agent, "build_manifest", lambda request, policy: _manifest(browser=False, visual=False)
    )
    sink = MemorySink()
    result = run_mission(
        MissionRequest(
            objective="Write a JSON report with total_revenue",
            dry_run=False,
            workspace_write=True,
            output_schema=OutputContract(kind="object", artifact_fields=["total_revenue"]),
            max_steps=8,
        ),
        sink,
        provider=ScriptedProvider(
            [
                ModelCompletion(
                    kind="tool",
                    provider="scripted",
                    model_id="scripted",
                    tool_id="artifact_write",
                    arguments={"relative_path": "report.json", "content": '{"wrong_key": 1}'},
                ),
                ModelCompletion(
                    kind="finish",
                    provider="scripted",
                    model_id="scripted",
                    answer='{"wrong_key": 1}',
                    disposition="answer_produced",
                ),
                ModelCompletion(
                    kind="tool",
                    provider="scripted",
                    model_id="scripted",
                    tool_id="artifact_write",
                    arguments={
                        "relative_path": "report2.json",
                        "content": '{"total_revenue": 500}',
                    },
                ),
                ModelCompletion(
                    kind="finish",
                    provider="scripted",
                    model_id="scripted",
                    answer='{"total_revenue": 500}',
                    disposition="answer_produced",
                ),
            ]
        ),
    )
    assert result.status is TerminalStatus.COMPLETED
    interventions = [e for e in sink.events if e.event_type is EventType.RUNTIME_INTERVENTION]
    assert len(interventions) == 1
    assert interventions[0].failure_class == "incomplete_artifact_fields"
    traj = trajectory_metrics(sink.events, result_error=None)
    assert traj["runtime_interventions"] == 1
    assert traj["recommended_modality"] == "programmatic"


def test_runtime_evaluator_catches_open_dialog_and_empty_editor() -> None:
    disc = evaluate_runtime_finish(
        disposition="answer_produced",
        unsupported=False,
        observations=[
            {
                "tool_id": "desktop_click",
                "ok": True,
                "output": {"active_app": "editor", "scene": {"dialog": "Save As"}},
            }
        ],
        artifacts=[],
        required_capabilities={"visual"},
    )
    assert disc is not None and disc[0] == "dialog_still_open"


def test_analytics_preserves_unknown_metrics_as_null() -> None:
    fake_report: dict[str, Any] = {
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
                        "workspace_ref": "workspaces/r1",
                        "status": "completed",
                        "verification": "unverifiable",
                        "graded_ok": True,
                        "latency_s": 4.2,
                        "artifact_correct": None,
                        "trajectory": {
                            "recommended_modality": "programmatic",
                            "initial_selected_modality": "programmatic",
                            "routing_matched_recommendation": True,
                            "executed_modalities": ["programmatic"],
                            "attempted_modality_transitions": 0,
                            "modality_transitions": 0,
                            "failed_modality_transitions": 0,
                            "runtime_interventions": 0,
                            "session_starts": {"browser": 0, "visual": 0},
                            "session_startup_ms": {"browser": [], "visual": []},
                            "primary_model_calls": 2,
                            "primary_tokens": None,
                            "unauthorized_attempts": 0,
                        },
                        "vision_calls": None,
                        "vision_tokens": None,
                    }
                ],
            }
        ],
    }
    dataset = build_analytics_dataset(fake_report)
    assert dataset["token_consumption"]["primary_total"] is None
    assert dataset["token_consumption"]["vision_total"] is None
    assert dataset["false_positive_verified_completion_rate"] is None
    assert dataset["routing_decision_accuracy"]["rate"] == 1.0
    md = render_analytics_markdown(dataset)
    assert "unknown" in md
