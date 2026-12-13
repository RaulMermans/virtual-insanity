from __future__ import annotations

import json
from pathlib import Path

from evals.graders import FINANCIAL_DEV, grade_artifact_text, grade_financial
from evals.harness import runtime_request

from virtual_insanity.core.graph import run_mission
from virtual_insanity.models.base import ModelCompletion
from virtual_insanity.models.scripted import ScriptedProvider
from virtual_insanity.observability.local_sink import MemorySink

ROOT = Path(__file__).resolve().parents[2]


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
