from __future__ import annotations

import json
from pathlib import Path

from virtual_insanity.core.contracts import MissionRequest
from virtual_insanity.core.graph import run_mission
from virtual_insanity.models.base import ModelCompletion
from virtual_insanity.models.scripted import ScriptedProvider
from virtual_insanity.observability.local_sink import MemorySink

CASES = Path(__file__).resolve().parents[2] / "evals" / "cases" / "agent-scripted.jsonl"


def _completion(item: dict[str, object]) -> ModelCompletion:
    return ModelCompletion.model_validate(item)


def test_scripted_eval_suite() -> None:
    lines = CASES.read_text(encoding="utf-8").splitlines()
    assert lines
    for line in lines:
        case = json.loads(line)
        completions = [_completion(item) for item in case["script"]]
        result = run_mission(
            MissionRequest(
                objective=case["objective"],
                dry_run=False,
                max_steps=case.get("max_steps", 8),
            ),
            MemorySink(),
            provider=ScriptedProvider(completions),
        )
        assert result.status.value == case["expect_status"], case["id"]
        if "expect_answer" in case:
            assert result.output.get("answer") == case["expect_answer"], case["id"]
        # Scripted success is not a claim of model competence.
        assert case.get("intelligence_claim") is not True
