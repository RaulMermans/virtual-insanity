"""Bounded local model qualification. Never downloads models."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from virtual_insanity.core.contracts import MissionRequest, TerminalStatus
from virtual_insanity.core.graph import run_mission
from virtual_insanity.models.ollama import DEFAULT_OLLAMA_URL, OllamaProvider
from virtual_insanity.observability.local_sink import MemorySink

MISSIONS = [
    {
        "id": "calc-17-34",
        "objective": "Calculate 17 times 34. Use the calculator tool, then finish with the number.",
        "expect": "578",
    },
    {
        "id": "lookup-oslo",
        "objective": "Look up Oslo in the cities dataset and finish with the country name.",
        "expect": "Norway",
    },
]


def listed_models(provider: OllamaProvider) -> bool:
    descriptor = provider.describe()
    return descriptor.reachable and descriptor.operational


def main() -> int:
    models = sys.argv[1:]
    if not models:
        models = ["hf-qwen3-0.6b-bf16:50968a4"]
    report: list[dict[str, object]] = []
    for model in models:
        provider = OllamaProvider(model, base_url=DEFAULT_OLLAMA_URL, timeout_seconds=60.0)
        if not listed_models(provider):
            report.append(
                {
                    "model": model,
                    "infrastructure": "blocked",
                    "reason": "model not listed or ollama unreachable",
                    "intelligence_claim": False,
                }
            )
            continue
        for mission in MISSIONS:
            started = time.monotonic()
            result = run_mission(
                MissionRequest(
                    objective=mission["objective"],
                    dry_run=False,
                    max_steps=8,
                    timeout_seconds=90.0,
                    max_model_calls=8,
                ),
                MemorySink(),
                provider=provider,
            )
            elapsed = time.monotonic() - started
            competent = result.status is TerminalStatus.SUCCEEDED and mission["expect"] in str(
                result.output.get("answer")
            )
            report.append(
                {
                    "model": model,
                    "mission": mission["id"],
                    "status": result.status.value,
                    "verification": result.verification_status.value,
                    "latency_s": round(elapsed, 3),
                    "steps": result.steps_executed,
                    "competent": competent,
                    "infrastructure": "ok",
                    "intelligence_claim": False,
                    "answer": result.output.get("answer"),
                    "error": None if result.error is None else result.error.code,
                }
            )
    Path("eval-qualify-results.json")
    json.dump({"results": report}, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
