"""Live research-mission runner using the qualified execution profile."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evals.graders import GRADER_VERSION, grade_task
from evals.harness import runtime_request
from evals.run_benchmark import _load_jsonl
from virtual_insanity.core.graph import run_mission
from virtual_insanity.models.ollama import DEFAULT_OLLAMA_URL, PROMPT_VERSION, OllamaProvider
from virtual_insanity.observability.local_sink import MemorySink
from virtual_insanity.profiles import QUALIFIED_DIGEST, apply_profile_env, load_execution_profile


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--profile", type=Path, default=ROOT / "evals/profiles/qualified-react.json"
    )
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--task-id", action="append", dest="task_ids")
    args = parser.parse_args()
    profile = load_execution_profile(args.profile)
    for key, value in apply_profile_env(profile).items():
        os.environ[key] = value
    cases = _load_jsonl(ROOT / "evals/competence/v1/research.jsonl")
    if args.task_ids:
        wanted = set(args.task_ids)
        cases = [case for case in cases if case.get("id") in wanted]
    provider = OllamaProvider(
        profile.model,
        base_url=DEFAULT_OLLAMA_URL,
        timeout_seconds=180.0,
        action_protocol=profile.protocol,
        temperature=profile.temperature,
    )
    identity = provider.describe()
    report: dict[str, object] = {
        "suite": "research",
        "started_at": datetime.now(UTC).isoformat(),
        "profile": profile.model_dump(),
        "prompt_version": PROMPT_VERSION,
        "grader_version": GRADER_VERSION,
        "model_digest": identity.digest,
        "digest_matches_qualified": identity.digest == QUALIFIED_DIGEST,
        "tasks": [],
    }
    passed = 0
    for case in cases:
        started = time.monotonic()
        request = runtime_request(dict(case), attach_acceptance=False)
        try:
            result = run_mission(request, MemorySink(), provider=provider)
            elapsed = time.monotonic() - started
            grade = grade_task(result, dict(case), workspace_root=None)
            ok = bool(grade.get("ok"))
            passed += int(ok)
            report["tasks"].append(  # type: ignore[union-attr]
                {
                    "id": case.get("id"),
                    "run_id": result.run_id,
                    "ok": ok,
                    "answer": result.output.get("answer"),
                    "status": result.status.value,
                    "error": None if result.error is None else result.error.code,
                    "latency_s": round(elapsed, 3),
                    "steps": result.steps_executed,
                    "finish_disposition": None
                    if result.finish_disposition is None
                    else result.finish_disposition.value,
                }
            )
        except Exception as exc:
            elapsed = time.monotonic() - started
            report["tasks"].append(  # type: ignore[union-attr]
                {
                    "id": case.get("id"),
                    "ok": False,
                    "error": type(exc).__name__,
                    "latency_s": round(elapsed, 3),
                }
            )
    report["passed"] = passed
    report["total"] = len(cases)
    target = args.out or (
        ROOT / "evals" / "results" / f"sprint-04-research-{profile.model.replace(':', '-')}.json"
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    json.dump({"passed": passed, "total": len(cases), "out": str(target)}, sys.stdout)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
