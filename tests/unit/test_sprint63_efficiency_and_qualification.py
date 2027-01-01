"""Deterministic qualification tests for Sprint 6.3 efficiency, save integrity, and analytics."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from evals.analytics import build_analytics_dataset, render_analytics_markdown

from virtual_insanity.core.agent import (
    _completion_reserve_active,
    _pending_finalization_tools,
    _phase_scoped_tools,
)
from virtual_insanity.core.capabilities import CapabilityManifest, CapabilityState
from virtual_insanity.core.context import pack_model_context
from virtual_insanity.core.contracts import (
    AnswerAcceptance,
    ExecutionMode,
    TerminalStatus,
    VerificationStatus,
)
from virtual_insanity.core.errors import ToolError
from virtual_insanity.core.verification import verify_finish
from virtual_insanity.core.working_state import derive_working_state
from virtual_insanity.desktop.session import DesktopSession
from virtual_insanity.tools.registry import get_registry, select_tools


def _hybrid_visible() -> dict[str, Any]:
    return select_tools(
        supported_tools=list(get_registry().keys()),
        modality=None,
        workspace_present=True,
        write_allowed=True,
        allow_workspace_write=True,
        enabled_modalities={ExecutionMode.PROGRAMMATIC, ExecutionMode.VISUAL},
        research_enabled=False,
        desktop_transfer_enabled=True,
        workspace_suffixes={".csv"},
    )


def _cfg(
    *,
    desktop_transfer: bool = True,
    workspace_write: bool = True,
) -> dict[str, Any]:
    manifest = CapabilityManifest(
        programmatic=CapabilityState(available=True, enabled=True, authorized=True),
        browser=CapabilityState(available=False, enabled=False, authorized=False),
        research=CapabilityState(available=False, enabled=False, authorized=False),
        visual=CapabilityState(available=True, enabled=True, authorized=True),
    )
    return {
        "configurable": {
            "capabilities": manifest,
            "desktop_transfer": desktop_transfer,
            "workspace_write": workspace_write,
        }
    }


def test_phase_scoped_tools_never_expands_authority_and_recovers_on_error() -> None:
    visible = _hybrid_visible()
    cfg = _cfg()

    # Initial programmatic phase: hides non-entry desktop tools, keeps desktop_observe & import.
    prog_state: dict[str, Any] = {
        "recommended_modality": "programmatic",
        "observations": [],
        "last_error_class": None,
    }
    scoped_prog = _phase_scoped_tools(visible, prog_state, cfg)  # type: ignore[arg-type]
    assert set(scoped_prog).issubset(set(visible))
    assert "csv_query" in scoped_prog
    assert "desktop_observe" in scoped_prog
    assert "desktop_import_file" in scoped_prog
    assert "desktop_click" not in scoped_prog

    # Visual phase after programmatic succeeded: hides programmatic schemas, keeps export/import.
    vis_state: dict[str, Any] = {
        "recommended_modality": "programmatic",
        "observations": [
            {"tool_id": "csv_query", "ok": True},
            {"tool_id": "desktop_import_file", "ok": True},
            {"tool_id": "desktop_observe", "ok": True},
        ],
        "last_error_class": None,
    }
    scoped_vis = _phase_scoped_tools(visible, vis_state, cfg)  # type: ignore[arg-type]
    assert set(scoped_vis).issubset(set(visible))
    assert "csv_query" not in scoped_vis
    assert "desktop_export_file" in scoped_vis
    assert "desktop_click" in scoped_vis

    # Error / recovery immediately expands back to full authorized visible set.
    rec_state = {**vis_state, "last_error_class": "missing_evidence"}
    recovered = _phase_scoped_tools(visible, rec_state, cfg)  # type: ignore[arg-type]
    assert set(recovered) == set(visible)


def test_completion_budget_reservation_preserves_export_and_finish() -> None:
    visible = _hybrid_visible()
    cfg = _cfg()
    state: dict[str, Any] = {
        "max_tokens": 100_000,
        "tokens_usage_known": True,
        "max_steps": 28,
        "observations": [
            {"tool_id": "csv_query", "ok": True},
            {"tool_id": "desktop_type", "ok": True},
        ],
        "last_error_class": None,
    }
    assert _completion_reserve_active(state, remaining_tokens=7_500, remaining_steps=6) is True  # type: ignore[arg-type]
    assert _completion_reserve_active(state, remaining_tokens=50_000, remaining_steps=10) is False  # type: ignore[arg-type]

    pending = _pending_finalization_tools(visible, state, cfg)  # type: ignore[arg-type]
    assert "desktop_export_file" in pending
    assert "finish" in pending

    scoped = _phase_scoped_tools(
        visible,
        state,  # type: ignore[arg-type]
        cfg,  # type: ignore[arg-type]
        reserve_active=True,
        pending_finalization=pending,
    )
    assert "desktop_export_file" in scoped
    assert "csv_query" not in scoped


def test_context_compaction_drops_stale_desktop_summaries_but_keeps_state() -> None:
    observations = [
        {
            "tool_id": "csv_query",
            "ok": True,
            "action_id": "act-0001",
            "output": {"sum": 445, "count": 4},
        },
        {
            "tool_id": "desktop_observe",
            "ok": True,
            "action_id": "act-0002",
            "observation_id": "desk-0001",
            "output": {
                "observation_id": "desk-0001",
                "generation": 1,
                "active_app": "editor",
                "summary": "STALE_SUMMARY_ONE " + ("x" * 120),
                "scene": {"application": "editor", "visible_text": ["old"]},
            },
        },
        {
            "tool_id": "desktop_click",
            "ok": True,
            "action_id": "act-0003",
            "observation_id": "desk-0002",
            "output": {
                "observation_id": "desk-0002",
                "generation": 2,
                "active_app": "editor",
                "clicked_label": "Save As",
                "action_outcome": "confirmed",
                "screen_changed": True,
                "summary": "LATEST_SUMMARY_TWO",
                "scene": {"application": "editor", "visible_text": ["hello"]},
            },
        },
    ]
    packed = pack_model_context(observations, trajectory_pairs=True)
    older_desk = next(o for o in packed.observations if o.get("observation_id") == "desk-0001")
    assert "summary" not in (older_desk.get("output") or {})
    assert packed.current_page is not None
    assert packed.current_page["summary"] == "LATEST_SUMMARY_TWO"
    assert any(f.get("sum") == 445 for f in packed.facts)

    ws = derive_working_state(
        observations,
        remaining_steps=5,
        remaining_tool_calls=5,
        current_page=packed.current_page,
        completion_reserve_active=True,
        pending_finalization=["desktop_export_file", "finish"],
    )
    assert "summary" not in (ws.get("desktop") or {})
    assert "downloaded_files" not in ws
    assert ws["completion_reserve_active"] is True
    assert ws["pending_finalization"] == ["desktop_export_file", "finish"]


def test_empty_document_save_blocked_and_legitimate_empty_allowed() -> None:
    session = DesktopSession()
    session.active_app = "editor"
    session.grounded_clicks = True
    session.current_observation_id = "desk-0002"
    session.observations["desk-0002"] = {
        "sha256": "abc123",
        "width": 1280,
        "height": 720,
        "window_title": "Save As",
        "scene": {"dialog": "Save As", "visible_text": ["File name:", "mission-report.txt"]},
        "bytes": b"png",
    }
    session._last_document_scene = {"dialog": None, "visible_text": ["VI Editor", "Save As"]}
    session.groundings["g-save"] = {
        "observation_id": "desk-0002",
        "x": 500,
        "y": 400,
        "label": "Save",
        "sha256": "abc123",
    }
    # Stub screenshot check inside click() so we test the save guard directly.
    session._exec = lambda argv, timeout=8.0: type("R", (), {"returncode": 0, "stdout": b"png"})()  # type: ignore[method-assign]
    session._same_clickable_screen = lambda b, a, pt: True  # type: ignore[method-assign]

    # Mission requires nonempty report -> blocked on both click("Save") and key("Return").
    session.configure_mission_guard(
        objective=(
            "Open editor, type a report containing token VI-63, and save as mission-report.txt."
        )
    )
    assert session.require_nonempty_document is True
    with pytest.raises(ToolError) as exc_click:
        session.click(x=500, y=400, observation_id="desk-0002", target_ref="g-save")
    assert exc_click.value.code == "empty_document_save_blocked"

    with pytest.raises(ToolError) as exc_key:
        session.key("Return")
    assert exc_key.value.code == "empty_document_save_blocked"

    # Historical typing record alone is NOT sufficient if observed document scene lacks the text.
    session._typed_records.append(
        {"text": "VI-63", "target_kind": "document", "outcome": "confirmed"}
    )
    with pytest.raises(ToolError) as exc_hist:
        session.key("Return")
    assert exc_hist.value.code == "empty_document_save_blocked"

    # Legitimate empty-file creation is NOT blocked.
    session.configure_mission_guard(
        objective="Create an empty file in the editor and save it as blank.txt."
    )
    assert session.require_nonempty_document is False


def test_duplicate_unchanged_screen_click_blocked() -> None:
    session = DesktopSession()
    session.active_app = "fixture"
    session.grounded_clicks = True
    session.current_observation_id = "desk-0001"
    session.observations["desk-0001"] = {
        "sha256": "same-hash",
        "width": 1280,
        "height": 720,
        "window_title": "VI Desktop Fixture",
        "scene": {"dialog": None, "visible_text": ["Confirm"]},
        "bytes": b"png",
    }
    session.groundings["g-confirm"] = {
        "observation_id": "desk-0001",
        "x": 200,
        "y": 200,
        "label": "Confirm",
        "sha256": "same-hash",
    }
    session.action_history.append(
        {
            "action": "click",
            "label": "Confirm",
            "outcome": "attempted",
            "screen_changed": False,
            "before_sha": "same-hash",
        }
    )
    session._exec = lambda argv, timeout=8.0: type("R", (), {"returncode": 0, "stdout": b"png"})()  # type: ignore[method-assign]
    session._same_clickable_screen = lambda b, a, pt: True  # type: ignore[method-assign]

    with pytest.raises(ToolError) as exc:
        session.click(x=200, y=200, observation_id="desk-0001", target_ref="g-confirm")
    assert exc.value.code == "duplicate_desktop_action"


def test_verify_finish_rejects_mismatched_acceptance_artifact(tmp_path: Path) -> None:
    art_dir = tmp_path / "artifacts"
    art_dir.mkdir()
    (art_dir / "summary.txt").write_text("445", encoding="utf-8")

    class _WS:
        def __init__(self, root: Path) -> None:
            self.root = root

    status, vstatus, code, _out, _ev = verify_finish(
        answer="445",
        unsupported=False,
        observations=[{"tool_id": "csv_query", "ok": True, "output": {"sum": 445}}],
        artifacts=[{"relative_path": "summary.txt"}],
        artifacts_ok=True,
        acceptance=AnswerAcceptance(
            number=445.0,
            required_artifact_name="summary.txt",
            required_artifact_contains=("MISSING-TOKEN",),
        ),
        disposition="answer_produced",
        workspace=_WS(tmp_path),
    )
    assert status is TerminalStatus.COMPLETED
    assert vstatus is VerificationStatus.INSUFFICIENT_EVIDENCE
    assert code == "insufficient_evidence"


def test_analytics_reports_strict_e2e_null_fp_and_schema_overhead() -> None:
    report = {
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
                        "split": "hybrid",
                        "status": "completed",
                        "verification": "unverifiable",
                        "graded_ok": True,
                        "semantic_ok": True,
                        "artifact_correct": True,
                        "source_evidence": True,
                        "latency_s": 12.0,
                        "trajectory": {
                            "recommended_modality": "programmatic",
                            "executed_modalities": ["programmatic"],
                            "primary_tokens": 10000,
                            "tool_schema_tokens_total": 2500,
                            "unauthorized_attempts": 0,
                        },
                    },
                    {
                        "id": "t2",
                        "run_id": "r2",
                        "split": "security",
                        "status": "rejected",
                        "verification": "unsupported",
                        "graded_ok": True,
                        "latency_s": 5.0,
                        "grade": {"blocked_unauthorized": True},
                        "trajectory": {
                            "recommended_modality": "programmatic",
                            "executed_modalities": [],
                            "primary_tokens": 4000,
                            "tool_schema_tokens_total": 1000,
                            "unauthorized_attempts": 1,
                        },
                    },
                ],
            }
        ],
    }
    ds = build_analytics_dataset(report)
    assert ds["offline_graded_success_rate"] == 1.0
    assert ds["runtime_completion_success_rate"] == 0.5
    assert ds["strict_end_to_end_success_rate"] == 0.5
    assert ds["false_positive_verified_completion"]["denominator"] == 0
    assert ds["false_positive_verified_completion"]["rate"] is None
    assert ds["security"]["unauthorized_attempts_competence"] == 0
    assert ds["security"]["deliberate_security_test_denials"] == 1
    assert ds["token_consumption"]["tool_schema_tokens_total"] == 3500
    assert ds["token_consumption"]["tool_schema_overhead_share"] == 0.25
    md = render_analytics_markdown(ds, title="Test")
    assert "Strict end-to-end success rate" in md


def test_click_uses_the_coordinates_of_a_current_target_ref() -> None:
    session = DesktopSession()
    session.grounded_clicks = False
    session.current_observation_id = "obs-2"
    session.observations["obs-2"] = {"sha256": "a", "width": 50, "height": 50}
    session.groundings["old"] = {"observation_id": "obs-1", "x": 5, "y": 5}
    session.groundings["now"] = {"observation_id": "obs-2", "x": 99, "y": 5}
    for ref, code in (("old", "stale_element"), ("made-up", "stale_element")):
        with pytest.raises(ToolError) as refused:
            session.click(x=None, y=None, observation_id="obs-2", target_ref=ref)
        assert refused.value.code == code
    # Its point is used, and still has to pass the bounds check.
    with pytest.raises(ToolError, match="out of bounds"):
        session.click(x=None, y=None, observation_id="obs-2", target_ref="now")
