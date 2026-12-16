from __future__ import annotations

import json
from pathlib import Path

from evals.graders import FINANCIAL_DEV, grade_artifact_text, grade_desktop_state, grade_financial
from evals.harness import evaluation_status, resolve_eval_workspace, runtime_request

from virtual_insanity.core.graph import run_mission
from virtual_insanity.models.base import ModelCompletion
from virtual_insanity.models.scripted import ScriptedProvider
from virtual_insanity.observability.local_sink import MemorySink

ROOT = Path(__file__).resolve().parents[2]


def test_desktop_grader_requires_saved_file_and_requested_accept(tmp_path: Path) -> None:
    from datetime import UTC, datetime

    from virtual_insanity.core.contracts import MissionResult, TerminalStatus

    now = datetime.now(UTC)
    result = MissionResult(
        run_id="abcdefgh",
        status=TerminalStatus.COMPLETED,
        output={"evidence_refs": [{"tool_id": "desktop_click", "ok": True}]},
        steps_executed=1,
        started_at=now,
        completed_at=now,
        duration_ms=1,
        dry_run=False,
    )
    private = tmp_path / "private" / "desktop"
    private.mkdir(parents=True)
    (private / "state.json").write_text(
        json.dumps(
            {
                "saved": True,
                "saved_path": "/home/viworker/mission-report.txt",
                "field_value": "VI-S5-ORBIT north dock",
                "clicked": [],
            }
        ),
        encoding="utf-8",
    )
    editor_expected = {
        "saved": True,
        "report_filename": "mission-report.txt",
        "report_contains_all": ["VI-S5-ORBIT", "north dock"],
    }
    assert not grade_desktop_state(result, editor_expected, workspace_root=tmp_path)["ok"]
    (private / "mission-report.txt").write_text("VI-S5-ORBIT north dock", encoding="utf-8")
    assert grade_desktop_state(result, editor_expected, workspace_root=tmp_path)["ok"]
    assert not grade_desktop_state(
        result, {"field_contains": "VI-S5-ORBIT", "clicked": "Accept"}, workspace_root=tmp_path
    )["ok"]


def test_scripted_financial_runtime_is_unverifiable_but_grader_passes() -> None:
    cases = ROOT / "evals" / "cases" / "programmatic.jsonl"
    case = None
    for line in cases.read_text(encoding="utf-8").splitlines():
        item = json.loads(line)
        if item.get("id") == "financial-analysis":
            case = item
            break
    assert case is not None
    completions = [ModelCompletion.model_validate(item) for item in case["script"]]
    result = run_mission(
        runtime_request(case, attach_acceptance=False),
        MemorySink(),
        provider=ScriptedProvider(completions),
    )
    assert result.verification_status.value == "unverifiable"
    assert result.status.value == "completed"
    import os

    workspace = Path(os.environ["VI_DATA_DIR"]) / "workspaces" / result.run_id
    grade = grade_financial(result, FINANCIAL_DEV, workspace_root=workspace)
    assert grade["ok"] is True
    assert grade["checks"]["artifact_named_values"] is True
    assert result.objective_correct is None


def test_financial_grader_requires_named_artifact_fields(tmp_path: Path) -> None:
    from datetime import UTC, datetime

    from virtual_insanity.core.contracts import ArtifactRef, MissionResult, TerminalStatus

    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "report.json").write_text(
        json.dumps({"total_2024": 445, "strongest_segment": "Software"}),
        encoding="utf-8",
    )
    now = datetime.now(UTC)
    result = MissionResult(
        run_id="abcdefgh",
        status=TerminalStatus.COMPLETED,
        output={
            "answer": "445",
            "evidence_refs": [{"tool_id": "csv_query", "ok": True}],
        },
        steps_executed=3,
        started_at=now,
        completed_at=now,
        duration_ms=1.0,
        dry_run=False,
        artifacts=[
            ArtifactRef(
                artifact_id="a1",
                relative_path="report.json",
                content_type="application/json",
                size_bytes=8,
                sha256="a" * 64,
            )
        ],
    )
    grade = grade_financial(result, FINANCIAL_DEV, workspace_root=workspace)
    assert grade["ok"] is False
    assert grade["artifact_correct"] is False
    assert grade["semantic_ok"] is False


def test_financial_semantic_values_with_synonym_keys(tmp_path: Path) -> None:
    from datetime import UTC, datetime

    from virtual_insanity.core.contracts import ArtifactRef, MissionResult, TerminalStatus

    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "report.json").write_text(
        json.dumps(
            {
                "year_over_year_growth_percent": 27.14,
                "strongest_segment": "Software",
                "rev_2023": 350,
                "rev_2024": 445,
            }
        ),
        encoding="utf-8",
    )
    now = datetime.now(UTC)
    result = MissionResult(
        run_id="abcdefgh",
        status=TerminalStatus.COMPLETED,
        output={"answer": "done", "evidence_refs": [{"tool_id": "csv_query", "ok": True}]},
        steps_executed=3,
        started_at=now,
        completed_at=now,
        duration_ms=1.0,
        dry_run=False,
        artifacts=[
            ArtifactRef(
                artifact_id="a1",
                relative_path="report.json",
                content_type="application/json",
                size_bytes=8,
                sha256="a" * 64,
            )
        ],
    )
    grade = grade_financial(result, FINANCIAL_DEV, workspace_root=workspace)
    assert grade["semantic_ok"] is True
    assert grade["ok"] is False
    assert grade["format_ok"] is False


def test_artifact_text_grader_reads_file(tmp_path: Path) -> None:
    from datetime import UTC, datetime

    from virtual_insanity.core.contracts import ArtifactRef, MissionResult, TerminalStatus

    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "hello.txt").write_text("ok", encoding="utf-8")
    now = datetime.now(UTC)
    result = MissionResult(
        run_id="abcdefgh",
        status=TerminalStatus.COMPLETED,
        output={"answer": "ok"},
        steps_executed=2,
        started_at=now,
        completed_at=now,
        duration_ms=1.0,
        dry_run=False,
        artifacts=[
            ArtifactRef(
                artifact_id="a1",
                relative_path="hello.txt",
                content_type="text/plain",
                size_bytes=2,
                sha256="b" * 64,
            )
        ],
    )
    grade = grade_artifact_text(
        result,
        {"exact": "ok", "artifact_path": "hello.txt", "artifact_text": "ok"},
        workspace_root=workspace,
    )
    assert grade["ok"] is True
    assert grade["artifact_correct"] is True


def test_artifact_text_without_workspace_is_not_correct(tmp_path: Path) -> None:
    from datetime import UTC, datetime

    from virtual_insanity.core.contracts import ArtifactRef, MissionResult, TerminalStatus

    now = datetime.now(UTC)
    result = MissionResult(
        run_id="abcdefgh",
        status=TerminalStatus.COMPLETED,
        output={"answer": "Northwind-42"},
        steps_executed=2,
        started_at=now,
        completed_at=now,
        duration_ms=1.0,
        dry_run=False,
        artifacts=[
            ArtifactRef(
                artifact_id="a1",
                relative_path="artifacts/site-code.txt",
                content_type="text/plain",
                size_bytes=12,
                sha256="c" * 64,
            )
        ],
        workspace_id="abcdefgh",
    )
    missing = grade_artifact_text(
        result,
        {
            "exact": "Northwind-42",
            "artifact_path": "artifacts/site-code.txt",
            "artifact_text": "Northwind-42",
        },
        workspace_root=None,
    )
    assert missing["artifact_correct"] is False
    assert (
        evaluation_status(
            grader="artifact_text",
            workspace_status="workspace_missing",
            result=result,
            grade=missing,
        )
        == "workspace_missing"
    )
    workspace = tmp_path / "workspaces" / "abcdefgh"
    (workspace / "artifacts").mkdir(parents=True)
    (workspace / "artifacts" / "site-code.txt").write_text("Northwind-42", encoding="utf-8")
    found, status = resolve_eval_workspace(result, data_dir=tmp_path)
    assert status == "workspace_found"
    present = grade_artifact_text(
        result,
        {
            "exact": "Northwind-42",
            "artifact_path": "artifacts/site-code.txt",
            "artifact_text": "Northwind-42",
        },
        workspace_root=found,
    )
    assert present["ok"] is True
    assert present["artifact_correct"] is True


def test_hybrid_grader_counts_manifest_downloads_not_staged_inputs(tmp_path: Path) -> None:
    from datetime import UTC, datetime

    from evals.graders import grade_hybrid_financial

    from virtual_insanity.core.contracts import ArtifactRef, MissionResult, TerminalStatus

    workspace = tmp_path / "ws"
    (workspace / "inputs").mkdir(parents=True)
    (workspace / "meta").mkdir()
    (workspace / "artifacts").mkdir()
    (workspace / "inputs" / "in-001.csv").write_text("segment,revenue\nX,1\n", encoding="utf-8")
    (workspace / "artifacts" / "financial_report.json").write_text(
        json.dumps(
            {
                "strongest_segment": "Cloud",
                "total_revenue_2023": 400,
                "total_revenue_2024": 500,
                "yoy_growth_pct": 25.0,
            }
        ),
        encoding="utf-8",
    )
    (workspace / "meta" / "manifest.json").write_text(
        json.dumps(
            {
                "files": [
                    {
                        "file_id": "in-001",
                        "kind": "input",
                        "name": "seed.csv",
                        "sha256": "aa",
                        "size_bytes": 4,
                    },
                    {
                        "file_id": "in-002",
                        "kind": "download",
                        "name": "fy2023.csv",
                        "sha256": "bb",
                        "size_bytes": 10,
                    },
                    {
                        "file_id": "in-003",
                        "kind": "download",
                        "name": "fy2024.csv",
                        "sha256": "cc",
                        "size_bytes": 11,
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    now = datetime.now(UTC)
    result = MissionResult(
        run_id="abcdefgh",
        status=TerminalStatus.COMPLETED,
        output={
            "answer": "ok",
            "evidence_refs": [
                {"tool_id": "browser_download", "ok": True},
                {"tool_id": "csv_query", "ok": True},
            ],
        },
        steps_executed=4,
        started_at=now,
        completed_at=now,
        duration_ms=1.0,
        dry_run=False,
        artifacts=[
            ArtifactRef(
                artifact_id="a1",
                relative_path="artifacts/financial_report.json",
                content_type="application/json",
                size_bytes=8,
                sha256="d" * 64,
            )
        ],
    )
    expected = {
        "total_revenue_2023": 400.0,
        "total_revenue_2024": 500.0,
        "yoy_growth_pct": 25.0,
        "strongest_segment": "Cloud",
    }
    grade = grade_hybrid_financial(result, expected, workspace_root=workspace)
    assert [item["name"] for item in grade["downloaded_files"]] == ["fy2023.csv", "fy2024.csv"]
    assert grade["download_count"] == 2
    assert grade["ok"] is True
