"""Synthetic GAIA-style accuracy check: same objective wrapper and frozen budgets as
run_gaia.py, but on local tasks with known answers (no GAIA content). Results stay local."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from virtual_insanity.core.contracts import MissionRequest, OutputContract
from virtual_insanity.core.graph import run_mission
from virtual_insanity.gaia.fingerprint import FROZEN_BUDGETS
from virtual_insanity.models.ollama import DEFAULT_OLLAMA_URL, OllamaProvider
from virtual_insanity.observability.local_sink import MemorySink
from virtual_insanity.profiles import apply_profile_env, load_execution_profile


def normalize(text: str) -> str:
    text = re.sub(r"\s*,\s*", ",", text.strip().lower().rstrip("."))
    try:
        return repr(float(text.replace(",", "")))
    except ValueError:
        return text


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--profile", type=Path, default=ROOT / "evals/profiles/qualified-react.json"
    )
    parser.add_argument("--cases", type=Path, default=ROOT / "evals/competence/v2/gaia-style.jsonl")
    parser.add_argument("--task-id", action="append")
    args = parser.parse_args()
    profile = load_execution_profile(args.profile)
    os.environ.update(apply_profile_env(profile))
    provider = OllamaProvider(
        profile.model,
        base_url=DEFAULT_OLLAMA_URL,
        timeout_seconds=240.0,
        action_protocol=profile.protocol,
        temperature=profile.temperature,
    )
    lines = args.cases.read_text(encoding="utf-8").splitlines()
    cases = [json.loads(line) for line in lines if line.strip()]
    if args.task_id:
        cases = [c for c in cases if c["id"] in set(args.task_id)]
    correct = 0
    for case in cases:
        request = MissionRequest(
            objective=(
                "Answer the following question using authorized research tools and workspace "
                "files. Return only the exact answer with no prefix. "
                "If the evidence stays incomplete, still put your single best answer in "
                "finish.answer and keep the honest disposition. "
                f"Question: {case['question']}"
            ),
            dry_run=False,
            enable_research=True,
            max_steps=int(FROZEN_BUDGETS["max_steps"]),
            max_model_calls=int(FROZEN_BUDGETS["max_model_calls"]),
            max_tool_calls=int(FROZEN_BUDGETS["max_tool_calls"]),
            timeout_seconds=float(FROZEN_BUDGETS["timeout_seconds"]),
            max_tokens=int(FROZEN_BUDGETS["max_tokens"]),
            output_schema=OutputContract(kind="text"),
            metadata={"task_id": case["id"], "suite": "gaia-style", "split": "synthetic"},
        )
        started = time.monotonic()
        try:
            answer = str(
                run_mission(request, MemorySink(), provider=provider).output.get("answer") or ""
            )
        except Exception as exc:
            answer = f"<{type(exc).__name__}>"
        ok = normalize(answer) == normalize(case["expected"])
        correct += ok
        print(
            f"{'PASS' if ok else 'FAIL'} {case['id']:28} {time.monotonic() - started:6.1f}s "
            f"got={answer.strip()[:60]!r} want={case['expected']!r}",
            flush=True,
        )
    print(f"{profile.model}: {correct}/{len(cases)} correct")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
