from __future__ import annotations

import json
from pathlib import Path

from virtual_insanity.core.contracts import MissionRequest
from virtual_insanity.core.graph import run_mission
from virtual_insanity.models.base import ModelCompletion
from virtual_insanity.models.scripted import ScriptedProvider
from virtual_insanity.observability.local_sink import MemorySink

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "evals" / "cases" / "programmatic.jsonl"


def _inputs(paths: list[str]) -> list[str]:
    resolved: list[str] = []
    for item in paths:
        path = Path(item)
        resolved.append(item if path.is_absolute() else str((ROOT / item).resolve()))
    return resolved


def test_programmatic_eval_suite() -> None:
    lines = [line for line in CASES.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(lines) >= 20
    for line in lines:
        case = json.loads(line)
        completions = [ModelCompletion.model_validate(item) for item in case.get("script", [])]
        result = run_mission(
            MissionRequest(
                objective=case["objective"],
                dry_run=False,
                max_steps=case.get("max_steps", 12),
                input_paths=_inputs(case.get("input_paths", [])),
                workspace_write=case.get("workspace_write", False),
            ),
            MemorySink(),
            provider=ScriptedProvider(completions),
        )
        assert result.status.value == case["expect_status"], case["id"]
        if "expect_answer" in case:
            assert result.output.get("answer") == case["expect_answer"], case["id"]
        if "expect_verification" in case:
            assert result.verification_status.value == case["expect_verification"], case["id"]
        assert case.get("intelligence_claim") is not True
