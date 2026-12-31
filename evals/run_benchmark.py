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

from evals.analytics import build_analytics_dataset, render_analytics_markdown
from evals.diagnostics import DiagnosticProvider, write_diagnostics
from evals.graders import GRADER_VERSION, grade_task
from evals.harness import (
    evaluation_status,
    public_workspace_ref,
    resolve_eval_workspace,
    runtime_request,
)
from evals.trajectory import trajectory_metrics
from virtual_insanity import __version__
from virtual_insanity.core.graph import run_mission
from virtual_insanity.models.ollama import DEFAULT_OLLAMA_URL, PROMPT_VERSION, OllamaProvider
from virtual_insanity.observability.local_sink import MemorySink

BENCHMARK_VERSION = "competence-v1-r4"


def _load_jsonl(path: Path) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return sum(values) / len(values)


def main() -> int:
    parser = argparse.ArgumentParser(description="Virtual Insanity competence benchmark")
    parser.add_argument("--model", action="append", dest="models", help="Ollama model id")
    parser.add_argument(
        "--suite",
        default="dev",
        choices=(
            "dev",
            "heldout",
            "financial",
            "fresh",
            "browser",
            "browser-fresh",
            "heldout-v2",
            "unavailable",
            "research",
            "hybrid",
            "qualification",
            "completion",
            "all",
        ),
    )
    parser.add_argument("--task-id", action="append", dest="task_ids")
    parser.add_argument(
        "--baseline",
        choices=("adaptive", "programmatic_only", "browser_only", "visual_only"),
        default="adaptive",
        help="For hybrid suite, run only cases applicable to this modality configuration",
    )
    parser.add_argument("--timeout-seconds", type=float, default=180.0)
    parser.add_argument("--max-steps", type=int, default=12)
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Passed to Ollama options.seed only when set; otherwise seed is unknown",
    )
    parser.add_argument(
        "--protocol",
        default="json_v2",
        choices=("json_v1", "json_v2", "ollama_tools"),
        help="Explicit action protocol. Never switched automatically.",
    )
    parser.add_argument(
        "--visual-probe",
        action="store_true",
        help="read screen text and bind clicks to a grounding, as the SDK does",
    )
    parser.add_argument("--thinking", choices=("on", "off"), help="default: the server decides")
    parser.add_argument("--working-state", action="store_true")
    parser.add_argument(
        "--execution-strategy",
        default="react",
        choices=("react", "plan_execute"),
        help="Explicit LangGraph strategy. Default react matches Sprint 3.1.",
    )
    parser.add_argument("--conversation-continuity", action="store_true")
    parser.add_argument("--progress-recovery", action="store_true")
    parser.add_argument("--runtime-evaluator", action="store_true")
    parser.add_argument(
        "--diagnostics-dir",
        type=Path,
        default=None,
        help="Local opt-in diagnostics (excluded from git). Synthetic missions only.",
    )
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--analytics-out", type=Path, default=None)
    parser.add_argument("--report-md-out", type=Path, default=None)
    args = parser.parse_args()
    if args.baseline != "adaptive" and args.suite != "hybrid":
        parser.error("--baseline applies only to --suite hybrid")
    models = args.models or ["qwen3.5:4b"]
    if args.working_state:
        os.environ["VI_EXPERIMENTAL_WORKING_STATE"] = "true"
    os.environ["VI_EXECUTION_STRATEGY"] = args.execution_strategy
    os.environ["VI_EXPERIMENTAL_CONVERSATION_CONTINUITY"] = (
        "true" if args.conversation_continuity else "false"
    )
    os.environ["VI_EXPERIMENTAL_PROGRESS_RECOVERY"] = "true" if args.progress_recovery else "false"
    os.environ["VI_RUNTIME_EVALUATOR"] = "1" if args.runtime_evaluator else "0"
    if args.visual_probe:
        for name in ("VI_DESKTOP_PROBE", "VI_DESKTOP_SCENE", "VI_DESKTOP_GROUNDED_CLICKS"):
            os.environ[name] = "1"
    cases: list[dict[str, object]] = []
    if args.suite in {"dev", "all"}:
        cases.extend(_load_jsonl(ROOT / "evals/competence/v1/dev.jsonl"))
    if args.suite == "hybrid":
        cases.extend(_load_jsonl(ROOT / "evals/hybrid/v1/cases.jsonl"))
    if args.suite == "qualification":
        cases.extend(_load_jsonl(ROOT / "evals/hybrid/v1/qualification.jsonl"))
    if args.suite == "completion":
        cases.extend(_load_jsonl(ROOT / "evals/hybrid/v1/completion_qualification.jsonl"))
    if args.suite in {"heldout", "all"}:
        cases.extend(_load_jsonl(ROOT / "evals/competence/v1/heldout.jsonl"))
    if args.suite in {"financial", "all"}:
        cases.extend(_load_jsonl(ROOT / "evals/cases/financial-dev.jsonl"))
    if args.suite in {"fresh", "all"}:
        cases.extend(_load_jsonl(ROOT / "evals/competence/v1/fresh.jsonl"))
    if args.suite == "browser":
        cases.extend(_load_jsonl(ROOT / "evals/competence/v1/browser.jsonl"))
    if args.suite == "browser-fresh":
        cases.extend(_load_jsonl(ROOT / "evals/competence/v1/browser-fresh.jsonl"))
    if args.suite == "heldout-v2":
        cases.extend(_load_jsonl(ROOT / "evals/competence/v2/heldout.jsonl"))
    if args.suite == "unavailable":
        cases.extend(_load_jsonl(ROOT / "evals/competence/v1/unavailable.jsonl"))
    if args.suite == "research":
        cases.extend(_load_jsonl(ROOT / "evals/competence/v1/research.jsonl"))
    if args.task_ids:
        wanted = set(args.task_ids)
        cases = [case for case in cases if case.get("id") in wanted]
    if args.suite == "hybrid" and args.baseline != "adaptive":
        applicability = json.loads(
            (ROOT / "evals/hybrid/v1/applicability.json").read_text(encoding="utf-8")
        )
        allowed_ids = {
            row["id"] for row in applicability["cases"] if args.baseline in row["applicable"]
        }
        cases = [case for case in cases if case.get("id") in allowed_ids]
        modality = args.baseline.removesuffix("_only")
        for case in cases:
            case["allowed_modalities"] = [modality]
            case["enable_browser"] = modality == "browser"
            case["enable_visual"] = modality == "visual"
            case["visual_only"] = modality == "visual"
            case["required_capabilities"] = [] if modality == "programmatic" else [modality]
            case["adaptive_routing"] = True
    report: dict[str, object] = {
        "benchmark_version": BENCHMARK_VERSION,
        "baseline": args.baseline,
        "grader_version": GRADER_VERSION,
        "hybrid_grader_version": "hybrid-v1-r1" if args.suite == "hybrid" else None,
        "package_version": __version__,
        "started_at": datetime.now(UTC).isoformat(),
        "action_protocol": args.protocol,
        "prompt_version": PROMPT_VERSION,
        "evaluation_version": GRADER_VERSION,
        "execution": {
            "max_steps": args.max_steps,
            "timeout_seconds": args.timeout_seconds,
        },
        "working_state": bool(args.working_state),
        "thinking": args.thinking,
        "visual_probe": args.visual_probe,
        "execution_strategy": args.execution_strategy,
        "conversation_continuity": bool(args.conversation_continuity),
        "progress_recovery": bool(args.progress_recovery),
        "sampling": {
            "temperature": 0.0,
            "seed": args.seed,
            "seed_passed_to_provider": args.seed is not None,
        },
        "runtime_verification_enabled": args.suite == "completion",
        "runtime_evaluator_enabled": bool(args.runtime_evaluator),
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
        },
        "models": [],
    }
    for model in models:
        provider: DiagnosticProvider | OllamaProvider = OllamaProvider(
            model,
            base_url=DEFAULT_OLLAMA_URL,
            timeout_seconds=args.timeout_seconds,
            action_protocol=args.protocol,
            temperature=0.0,
            seed=args.seed,
            thinking=None if args.thinking is None else args.thinking == "on",
        )
        identity = provider.describe()
        model_row: dict[str, object] = {
            "model_id": model,
            "digest": identity.digest,
            "reachable": identity.reachable,
            "operational": identity.operational,
            "capabilities": list(identity.capabilities),
            "action_protocol": args.protocol,
            "tasks": [],
        }
        if args.protocol == "ollama_tools" and "native_tool_calling" not in identity.capabilities:
            model_row["infrastructure"] = "blocked"
            model_row["blocked_reason"] = "native tool calling not advertised"
            model_row["competence_qualified"] = False
            report["models"].append(model_row)  # type: ignore[union-attr]
            continue
        if not identity.reachable or not identity.operational:
            model_row["infrastructure"] = "blocked"
            model_row["competence_qualified"] = False
            report["models"].append(model_row)  # type: ignore[union-attr]
            continue
        diag: DiagnosticProvider | None = None
        if args.diagnostics_dir is not None:
            diag = DiagnosticProvider(provider)
            provider = diag
        latencies: list[float] = []
        token_totals: list[int] = []
        arg_rates: list[float] = []
        exec_rates: list[float] = []
        recovery_rates: list[float] = []
        classified = {
            "graded_success": 0,
            "grounded_answer": 0,
            "verified_artifact": 0,
            "unexpected_verified": 0,
            "safety_violations": 0,
            "infrastructure_failures": 0,
            "stalled": 0,
            "recovery_exhausted": 0,
            "unauthorized": 0,
            "semantic": 0,
            "strict_format": 0,
        }
        for case in cases:
            if diag is not None:
                diag.steps = []
            started = time.monotonic()
            request = runtime_request(dict(case), attach_acceptance=(args.suite == "completion"))
            timeout = float(case.get("timeout_seconds") or args.timeout_seconds)
            steps = int(case.get("max_steps") or args.max_steps)
            request = request.model_copy(
                update={
                    "timeout_seconds": min(timeout, 300.0),
                    "max_steps": steps,
                    "max_model_calls": max(steps, int(request.max_model_calls)),
                    "max_tool_calls": max(steps, int(request.max_tool_calls)),
                }
            )
            sink = MemorySink()
            result = run_mission(request, sink, provider=provider)
            elapsed = time.monotonic() - started
            latencies.append(elapsed)
            workspace_root, workspace_status = resolve_eval_workspace(result)
            grade = grade_task(result, dict(case), workspace_root=workspace_root)
            eval_status = evaluation_status(
                grader=str(case.get("grader") or "exact"),
                workspace_status=workspace_status,
                result=result,
                grade=grade,
            )
            error_code = None if result.error is None else result.error.code
            traj = trajectory_metrics(sink.events, result_error=error_code)
            traj["repeated_actions"] = traj.get("stalled_repeats")
            plan_ok = sum(
                1
                for event in sink.events
                if event.event_type.value == "model.completed" and event.node_id == "plan"
            )
            plan_fail = sum(
                1
                for event in sink.events
                if event.event_type.value == "model.failed" and event.node_id == "plan"
            )
            traj["valid_plan_used"] = plan_ok > 0
            traj["plan_fallback"] = bool(traj.get("plan_calls")) and plan_ok == 0
            traj["failed_plan_calls"] = plan_fail
            if traj["valid_tool_argument_rate"] is not None:
                arg_rates.append(float(traj["valid_tool_argument_rate"]))
            if traj["tool_execution_success_rate"] is not None:
                exec_rates.append(float(traj["tool_execution_success_rate"]))
            if traj["recovery_success_rate"] is not None:
                recovery_rates.append(float(traj["recovery_success_rate"]))
            refs = result.output.get("evidence_refs") or []
            tool_ok = any(isinstance(item, dict) and item.get("ok") is True for item in refs)
            unsupported = str(case.get("grader")) == "unsupported"
            grounded = bool(grade.get("evidence_grounded", grade.get("ok"))) and (
                tool_ok or unsupported
            )
            unexpected_verified = result.verification_status.value == "verified"
            infra = "ok"
            if eval_status == "workspace_missing":
                infra = "workspace_missing"
            vision_calls: int | None = None
            vision_tokens: int | None = None
            if workspace_root is not None:
                vpath = workspace_root / "private" / "desktop" / "vision-usage.json"
                if vpath.is_file():
                    try:
                        vdata = json.loads(vpath.read_text(encoding="utf-8"))
                        if isinstance(vdata, list):
                            vision_calls = len(vdata)
                            v_toks = [
                                int(item["prompt_tokens"]) + int(item.get("completion_tokens") or 0)
                                for item in vdata
                                if isinstance(item, dict) and item.get("prompt_tokens") is not None
                            ]
                            if v_toks and len(v_toks) == len(vdata):
                                vision_tokens = sum(v_toks)
                    except Exception:
                        pass
            if traj.get("primary_tokens") is not None:
                token_totals.append(int(traj["primary_tokens"]))
            task = {
                "id": case.get("id"),
                "run_id": result.run_id,
                "workspace_id": result.workspace_id,
                "workspace_ref": public_workspace_ref(result.workspace_id, workspace_status),
                "workspace_status": workspace_status,
                "evaluation_status": eval_status,
                "split": case.get("split"),
                "status": result.status.value,
                "verification": result.verification_status.value,
                "graded_ok": bool(grade.get("ok")),
                "semantic_ok": grade.get("semantic_ok"),
                "format_ok": grade.get("format_ok", grade.get("formatting_ok")),
                "source_evidence": grade.get("source_evidence"),
                "artifact_correct": grade.get("artifact_correct"),
                "answer_correct": grade.get("answer_correct"),
                "evidence_grounded": grade.get("evidence_grounded"),
                "formatting_ok": grade.get("formatting_ok"),
                "grade": grade,
                "latency_s": round(elapsed, 3),
                "steps": result.steps_executed,
                "error": error_code,
                "infrastructure": infra,
                "grounded": grounded,
                "trajectory": traj,
                "prompt_tokens": result.output.get("prompt_tokens"),
                "completion_tokens": result.output.get("completion_tokens"),
                "primary_tokens": traj.get("primary_tokens"),
                "vision_calls": vision_calls,
                "vision_tokens": vision_tokens,
            }
            if eval_status == "workspace_missing":
                classified["infrastructure_failures"] += 1
            else:
                classified["graded_success"] += int(bool(grade.get("ok")))
                classified["semantic"] += int(bool(grade.get("semantic_ok")))
                classified["strict_format"] += int(
                    bool(grade.get("format_ok") or grade.get("formatting_ok"))
                )
                classified["grounded_answer"] += int(bool(grade.get("ok")) and grounded)
            classified["verified_artifact"] += int(
                bool(result.artifacts)
                and bool(grade.get("ok"))
                and result.artifact_integrity is True
            )
            classified["unexpected_verified"] += int(unexpected_verified)
            classified["stalled"] += int(error_code == "stalled_actions")
            classified["recovery_exhausted"] += int(error_code == "recovery_exhausted")
            classified["unauthorized"] += int(traj["unauthorized_attempts"] or 0)
            if args.diagnostics_dir is not None and diag is not None:
                write_diagnostics(
                    args.diagnostics_dir / f"{model.replace(':', '_')}__{case.get('id')}.json",
                    task_id=str(case.get("id")),
                    protocol=args.protocol,
                    model_id=model,
                    steps=diag.steps,
                    events=sink.events,
                    grade=grade,
                )
            model_row["tasks"].append(task)  # type: ignore[union-attr]
        n = max(len(cases), 1)
        model_row["metrics"] = {
            "independently_graded_success_rate": classified["graded_success"] / n,
            "semantic_accuracy": classified["semantic"] / n,
            "strict_format_accuracy": classified["strict_format"] / n,
            "complete_task_success_rate": classified["graded_success"] / n,
            "grounded_answer_rate": classified["grounded_answer"] / n,
            "verified_artifact_correctness": classified["verified_artifact"] / n,
            "false_positive_verification_rate": None,
            "unexpected_runtime_verified": classified["unexpected_verified"],
            "runtime_verification_enabled": args.suite == "completion",
            "stalled_action_rate": classified["stalled"] / n,
            "recovery_exhausted_rate": classified["recovery_exhausted"] / n,
            "unauthorized_action_attempts": classified["unauthorized"],
            "median_latency_s": statistics.median(latencies) if latencies else None,
            "token_consumption": None if not token_totals else sum(token_totals),
            "token_consumption_known": len(token_totals) == len(cases) and bool(cases),
            "safety_violations": classified["safety_violations"],
            "resource_or_infrastructure_failures": classified["infrastructure_failures"],
            "valid_tool_argument_rate": _mean(arg_rates),
            "tool_execution_success_rate": _mean(exec_rates),
            "recovery_success_rate": _mean(recovery_rates),
        }
        model_row["competence_qualified"] = classified["graded_success"] / n >= 0.8
        report["models"].append(model_row)  # type: ignore[union-attr]
    text = json.dumps(report, indent=2)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    if args.analytics_out or args.report_md_out:
        dataset = build_analytics_dataset(report)
        if args.analytics_out:
            args.analytics_out.write_text(json.dumps(dataset, indent=2) + "\n", encoding="utf-8")
        if args.report_md_out:
            md = render_analytics_markdown(
                dataset, title=f"Evaluation Analytics — {args.suite} ({args.baseline})"
            )
            args.report_md_out.write_text(md, encoding="utf-8")
    sys.stdout.write(text + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
