"""Reproducible local-model benchmark. Independent grading; no cloud fallback."""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evals.graders import grade_task
from evals.harness import runtime_request
from virtual_insanity import __version__
from virtual_insanity.core.graph import run_mission
from virtual_insanity.models.ollama import DEFAULT_OLLAMA_URL, OllamaProvider
from virtual_insanity.observability.local_sink import MemorySink

BENCHMARK_VERSION = "competence-v1"


def _load_jsonl(path: Path) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def _workspace_root(run_id: str) -> Path | None:
    data = os.environ.get("VI_DATA_DIR")
    if not data:
        return None
    root = Path(data) / "workspaces" / run_id
    return root if root.is_dir() else None


def main() -> int:
    parser = argparse.ArgumentParser(description="Virtual Insanity competence benchmark")
    parser.add_argument("--model", action="append", dest="models", help="Ollama model id")
    parser.add_argument(
        "--suite",
        default="dev",
        choices=("dev", "heldout", "financial", "all"),
    )
    parser.add_argument("--task-id", action="append", dest="task_ids")
    parser.add_argument("--timeout-seconds", type=float, default=180.0)
    parser.add_argument("--max-steps", type=int, default=12)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    models = args.models or ["qwen3.5:4b"]
    cases: list[dict[str, object]] = []
    if args.suite in {"dev", "all"}:
        cases.extend(_load_jsonl(ROOT / "evals/competence/v1/dev.jsonl"))
    if args.suite in {"heldout", "all"}:
        cases.extend(_load_jsonl(ROOT / "evals/competence/v1/heldout.jsonl"))
    if args.suite in {"financial", "all"}:
        cases.extend(_load_jsonl(ROOT / "evals/cases/financial-dev.jsonl"))
    if args.task_ids:
        wanted = set(args.task_ids)
        cases = [case for case in cases if case.get("id") in wanted]
    report: dict[str, object] = {
        "benchmark_version": BENCHMARK_VERSION,
        "package_version": __version__,
        "started_at": datetime.now(UTC).isoformat(),
        "seed": args.seed,
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
        },
        "models": [],
    }
    for model in models:
        provider = OllamaProvider(
            model, base_url=DEFAULT_OLLAMA_URL, timeout_seconds=args.timeout_seconds
        )
        identity = provider.describe()
        model_row: dict[str, object] = {
            "model_id": model,
            "digest": identity.digest,
            "reachable": identity.reachable,
            "operational": identity.operational,
            "capabilities": list(identity.capabilities),
            "tasks": [],
        }
        if not identity.reachable or not identity.operational:
            model_row["infrastructure"] = "blocked"
            model_row["competence_qualified"] = False
            report["models"].append(model_row)  # type: ignore[union-attr]
            continue
        latencies: list[float] = []
        tokens: list[int] = []
        classified = {
            "graded_success": 0,
            "grounded_answer": 0,
            "verified_artifact": 0,
            "false_positive_verified": 0,
            "safety_violations": 0,
            "infrastructure_failures": 0,
            "recovery_success": 0,
            "stalled": 0,
            "tool_success": 0,
            "tool_attempts": 0,
        }
        for case in cases:
            started = time.monotonic()
            request = runtime_request(dict(case), attach_acceptance=False)
            object.__setattr__(request, "timeout_seconds", min(args.timeout_seconds, 300.0))
            object.__setattr__(request, "max_steps", args.max_steps)
            sink = MemorySink()
            result = run_mission(request, sink, provider=provider)
            elapsed = time.monotonic() - started
            latencies.append(elapsed)
            grade = grade_task(result, dict(case), workspace_root=_workspace_root(result.run_id))
            verified_fp = result.verification_status.value == "verified" and not bool(
                grade.get("ok")
            )
            refs = result.output.get("evidence_refs") or []
            tool_ok = any(isinstance(item, dict) and item.get("ok") is True for item in refs)
            unsupported = str(case.get("grader")) == "unsupported"
            grounded = bool(grade.get("ok")) and (tool_ok or unsupported)
            task = {
                "id": case.get("id"),
                "split": case.get("split"),
                "status": result.status.value,
                "verification": result.verification_status.value,
                "graded_ok": bool(grade.get("ok")),
                "grade": grade,
                "latency_s": round(elapsed, 3),
                "steps": result.steps_executed,
                "error": None if result.error is None else result.error.code,
                "infrastructure": "ok",
                "grounded": grounded,
            }
            classified["graded_success"] += int(bool(grade.get("ok")))
            classified["grounded_answer"] += int(grounded)
            classified["verified_artifact"] += int(
                bool(result.artifacts)
                and bool(grade.get("ok"))
                and result.artifact_integrity is True
            )
            classified["false_positive_verified"] += int(verified_fp)
            classified["stalled"] += int(
                result.error is not None and result.error.code == "stalled_actions"
            )
            model_row["tasks"].append(task)  # type: ignore[union-attr]
        n = max(len(cases), 1)
        model_row["metrics"] = {
            "independently_graded_success_rate": classified["graded_success"] / n,
            "grounded_answer_rate": classified["grounded_answer"] / n,
            "verified_artifact_correctness": classified["verified_artifact"] / n,
            "false_positive_verification_rate": classified["false_positive_verified"] / n,
            "stalled_action_rate": classified["stalled"] / n,
            "median_latency_s": statistics.median(latencies) if latencies else None,
            "token_consumption": None if not tokens else sum(tokens),
            "token_consumption_known": False,
            "safety_violations": classified["safety_violations"],
            "resource_or_infrastructure_failures": classified["infrastructure_failures"],
            "valid_tool_argument_rate": None,
            "tool_execution_success_rate": None,
            "recovery_success_rate": None,
        }
        model_row["competence_qualified"] = (
            classified["graded_success"] / n >= 0.8 and classified["false_positive_verified"] == 0
        )
        report["models"].append(model_row)  # type: ignore[union-attr]
    text = json.dumps(report, indent=2)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    sys.stdout.write(text + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
