from __future__ import annotations

import json
from pathlib import Path

from evals.graders import FINANCIAL_DEV, grade_financial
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
    assert result.objective_correct is None
