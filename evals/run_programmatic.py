"""Task-level programmatic evaluation runner. Scripted success is not intelligence."""

from __future__ import annotations

import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from evals.harness import runtime_request
from virtual_insanity.core.graph import run_mission
from virtual_insanity.models.base import ModelCompletion
from virtual_insanity.models.scripted import ScriptedProvider
from virtual_insanity.observability.local_sink import MemorySink

CASES = Path(__file__).resolve().parent / "cases" / "programmatic.jsonl"


def main() -> int:
    lines = CASES.read_text(encoding="utf-8").splitlines()
    results: list[dict[str, object]] = []
    failed = 0
    for line in lines:
        if not line.strip():
            continue
        case = json.loads(line)
        completions = [ModelCompletion.model_validate(item) for item in case.get("script", [])]
        result = run_mission(
            runtime_request(case, attach_acceptance=True),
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
