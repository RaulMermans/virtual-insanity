"""Task-level programmatic evaluation runner. Scripted success is not intelligence."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from virtual_insanity.core.contracts import MissionRequest
from virtual_insanity.core.graph import run_mission
from virtual_insanity.models.base import ModelCompletion
from virtual_insanity.models.scripted import ScriptedProvider
from virtual_insanity.observability.local_sink import MemorySink

ROOT = Path(__file__).resolve().parents[1]
CASES = Path(__file__).resolve().parent / "cases" / "programmatic.jsonl"


def _inputs(paths: list[str]) -> list[str]:
    resolved: list[str] = []
    for item in paths:
        path = Path(item)
        resolved.append(str(path if path.is_absolute() else (ROOT / path).resolve()))
    return resolved


def main() -> int:
    lines = CASES.read_text(encoding="utf-8").splitlines()
    results: list[dict[str, object]] = []
    failed = 0
    for line in lines:
        if not line.strip():
            continue
        case = json.loads(line)
        completions = [ModelCompletion.model_validate(item) for item in case.get("script", [])]
        payload = {
            "objective": case["objective"],
            "dry_run": False,
            "max_steps": case.get("max_steps", 12),
            "timeout_seconds": case.get("timeout_seconds", 30),
            "input_paths": _inputs(case.get("input_paths", [])),
            "workspace_write": case.get("workspace_write", False),
        }
        if case.get("output_dir"):
            payload["output_dir"] = case["output_dir"]
        result = run_mission(
            MissionRequest.model_validate(payload),
            MemorySink(),
            provider=ScriptedProvider(completions),
        )
        ok = result.status.value == case["expect_status"]
        if "expect_answer" in case:
            ok = ok and result.output.get("answer") == case["expect_answer"]
        if "expect_verification" in case:
            ok = ok and result.verification_status.value == case["expect_verification"]
        failed += int(not ok)
        results.append(
            {
                "id": case["id"],
                "ok": ok,
                "status": result.status.value,
                "verification": result.verification_status.value,
                "error": None if result.error is None else result.error.code,
                "intelligence_claim": False,
            }
        )
    json.dump({"results": results, "failed": failed}, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
