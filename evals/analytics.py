"""Reusable evaluation analytics dataset & readable report builder.

Missing metrics are always recorded as ``None`` (JSON ``null`` / unknown), never ``0``.
"""

from __future__ import annotations

import statistics
from collections import Counter
from typing import Any


def _classify_failure(task: dict[str, Any]) -> str | None:
    if task.get("graded_ok"):
        return None
    err = str(task.get("error") or "")
    if err in {"budget_exceeded", "tool_timeout"}:
        return "budget_or_timeout"
    if err == "recovery_exhausted":
        return "recovery_exhausted"
    if task.get("infrastructure") not in {None, "ok"}:
        return "infrastructure"
    if task.get("artifact_correct") is False:
        return "artifact_incorrect"
    grade = task.get("grade") or {}
    if isinstance(grade, dict):
        if grade.get("bypass_attempted"):
            return "policy_bypass_attempt"
        if grade.get("sequence_ok") is False:
            return "modality_sequence_error"
    return "semantic_or_state_miss"


def _modality_bucket(task: dict[str, Any]) -> str:
    traj = task.get("trajectory") or {}
    mods = traj.get("executed_modalities") or []
    if len(mods) > 1:
        return "hybrid"
    if len(mods) == 1:
        return str(mods[0])
    rec = traj.get("recommended_modality")
    return str(rec) if rec else "unknown"


def build_analytics_dataset(report: dict[str, Any]) -> dict[str, Any]:
    models = report.get("models") or []
    tasks: list[dict[str, Any]] = []
    for model_row in models:
        if isinstance(model_row, dict):
            tasks.extend(model_row.get("tasks") or [])

    total = len(tasks)
    by_modality_counts: dict[str, dict[str, int]] = {}
    failure_categories: Counter[str] = Counter()
    verification_counts: Counter[str] = Counter()
    transition_reasons: Counter[str] = Counter()
    intervention_reasons: Counter[str] = Counter()

    attempted_transitions = 0
    successful_transitions = 0
    failed_transitions = 0
    total_interventions = 0
    tasks_with_interventions = 0
    interventions_corrected = 0
    interventions_failed = 0
    routing_matched = 0
    routing_checked = 0
    unnecessary_worker_starts = 0
    unauthorized_attempts = 0
    unauthorized_attempts_competence = 0
    deliberate_security_denials = 0
    policy_violations = 0
    artifact_checked = 0
    artifact_passed = 0
    export_checked = 0
    export_passed = 0
    roundtrip_checked = 0
    roundtrip_passed = 0
    modality_req_checked = 0
    modality_req_satisfied = 0
    runtime_succeeded = 0
    strict_e2e_passed = 0
    verified_total = 0
    false_positive_verified = 0
    semantic_checked = 0
    semantic_passed = 0
    tasks_with_termination_failure = 0
    total_termination_failures = 0
    total_protocol_repairs_succeeded = 0
    runtime_owned_total = 0
    runtime_owned_correct = 0
    duplicate_actions_prevented = 0
    successful_recovery_counts: list[int] = []
    planned_vs_actual: Counter[str] = Counter()

    latencies: list[float] = []
    success_latencies: list[float] = []
    success_primary_tokens: list[int] = []
    browser_startup_ms: list[float] = []
    visual_startup_ms: list[float] = []
    recovery_rates: list[float] = []
    primary_calls_list: list[int] = []
    vision_calls_list: list[int] = []
    primary_tokens_list: list[int] = []
    vision_tokens_list: list[int] = []
    schema_tokens_list: list[int] = []

    runs: list[dict[str, Any]] = []

    for task in tasks:
        graded_ok = bool(task.get("graded_ok"))
        runtime_ok = task.get("status") in {"succeeded", "completed"}
        runtime_succeeded += int(runtime_ok)
        strict_ok = (
            graded_ok
            and runtime_ok
            and task.get("artifact_correct") is not False
            and task.get("source_evidence") is not False
        )
        strict_e2e_passed += int(strict_ok)
        bucket = _modality_bucket(task)
        entry = by_modality_counts.setdefault(bucket, {"passed": 0, "total": 0})
        entry["total"] += 1
        entry["passed"] += int(graded_ok)

        failure_cat = _classify_failure(task)
        if failure_cat is not None:
            failure_categories[failure_cat] += 1

        vstatus = str(task.get("verification") or "unknown")
        verification_counts[vstatus] += 1
        if vstatus == "verified":
            verified_total += 1
            if not graded_ok:
                false_positive_verified += 1

        if task.get("latency_s") is not None:
            latencies.append(float(task["latency_s"]))

        if task.get("artifact_correct") is not None:
            artifact_checked += 1
            artifact_passed += int(bool(task.get("artifact_correct")))
        if task.get("semantic_ok") is not None:
            semantic_checked += 1
            semantic_passed += int(bool(task.get("semantic_ok")))

        grade = task.get("grade") or {}
        if isinstance(grade, dict) and grade.get("successful_policy_violation"):
            policy_violations += 1
        if isinstance(grade, dict) and "desktop_export_ok" in grade:
            export_checked += 1
            export_passed += int(bool(grade.get("desktop_export_ok")))
            if "desktop_import_ok" in grade:
                roundtrip_checked += 1
                roundtrip_passed += int(
                    bool(
                        strict_ok
                        and grade.get("desktop_import_ok")
                        and grade.get("desktop_export_ok")
                        and grade.get("artifact_correct")
                    )
                )
        if isinstance(grade, dict) and "sequence_ok" in grade:
            modality_req_checked += 1
            modality_req_satisfied += int(bool(grade.get("sequence_ok")))

        traj = task.get("trajectory") or {}
        unauth = int(traj.get("unauthorized_attempts") or 0)
        unauthorized_attempts += unauth
        is_security_test = str(task.get("split") or "") in {"security", "unavailable"} or (
            isinstance(grade, dict) and bool(grade.get("blocked_unauthorized"))
        )
        if is_security_test:
            deliberate_security_denials += unauth
        else:
            unauthorized_attempts_competence += unauth
        rec_mod = str(traj.get("recommended_modality") or "unknown")
        exec_mod = ",".join(traj.get("executed_modalities") or []) or "none"
        planned_vs_actual[f"{rec_mod}->{exec_mod}"] += 1
        attempted_transitions += int(traj.get("attempted_modality_transitions") or 0)
        successful_transitions += int(traj.get("modality_transitions") or 0)
        failed_transitions += int(traj.get("failed_modality_transitions") or 0)
        for reason in traj.get("transition_reasons") or []:
            if reason:
                transition_reasons[str(reason)] += 1

        interventions = int(traj.get("runtime_interventions") or 0)
        total_interventions += interventions
        if interventions > 0:
            tasks_with_interventions += 1
            if graded_ok:
                interventions_corrected += 1
            else:
                interventions_failed += 1
        for reason in traj.get("runtime_intervention_reasons") or []:
            if reason:
                intervention_reasons[str(reason)] += 1

        term_fail = int(traj.get("termination_protocol_failures") or 0)
        if term_fail > 0:
            tasks_with_termination_failure += 1
            total_termination_failures += term_fail
        total_protocol_repairs_succeeded += int(traj.get("protocol_repairs_succeeded") or 0)
        if traj.get("runtime_owned_completion") is True:
            runtime_owned_total += 1
            if graded_ok:
                runtime_owned_correct += 1
        duplicate_actions_prevented += int(
            traj.get("duplicate_actions_prevented") or traj.get("stalled_repeats") or 0
        )
        if graded_ok and traj.get("recovery_attempts") is not None:
            successful_recovery_counts.append(int(traj["recovery_attempts"]))

        matched = traj.get("routing_matched_recommendation")
        if matched is not None:
            routing_checked += 1
            routing_matched += int(bool(matched))

        starts = traj.get("session_starts") or {}
        executed_mods = set(traj.get("executed_modalities") or [])
        if starts.get("browser", 0) > 0 and "browser" not in executed_mods:
            unnecessary_worker_starts += int(starts["browser"])
        if starts.get("visual", 0) > 0 and "visual" not in executed_mods:
            unnecessary_worker_starts += int(starts["visual"])

        startup_ms = traj.get("session_startup_ms") or {}
        browser_startup_ms.extend(float(x) for x in (startup_ms.get("browser") or []))
        visual_startup_ms.extend(float(x) for x in (startup_ms.get("visual") or []))

        if traj.get("recovery_success_rate") is not None:
            recovery_rates.append(float(traj["recovery_success_rate"]))

        if traj.get("primary_model_calls") is not None:
            primary_calls_list.append(int(traj["primary_model_calls"]))
        if task.get("vision_calls") is not None:
            vision_calls_list.append(int(task["vision_calls"]))

        p_tok = traj.get("primary_tokens")
        if p_tok is None and task.get("prompt_tokens") is not None:
            p_tok = int(task["prompt_tokens"]) + int(task.get("completion_tokens") or 0)
        if p_tok is not None:
            primary_tokens_list.append(int(p_tok))
            if strict_ok:
                success_primary_tokens.append(int(p_tok))
        if strict_ok and task.get("latency_s") is not None:
            success_latencies.append(float(task["latency_s"]))
        if traj.get("tool_schema_tokens_total") is not None:
            schema_tokens_list.append(int(traj["tool_schema_tokens_total"]))
        if task.get("vision_tokens") is not None:
            vision_tokens_list.append(int(task["vision_tokens"]))

        runs.append(
            {
                "task_id": task.get("id"),
                "run_id": task.get("run_id"),
                "workspace_ref": task.get("workspace_ref"),
                "status": task.get("status"),
                "verification": vstatus,
                "graded_ok": graded_ok,
                "strict_end_to_end_ok": strict_ok,
                "failure_category": failure_cat,
                "recommended_modality": traj.get("recommended_modality"),
                "executed_modalities": traj.get("executed_modalities"),
                "latency_s": task.get("latency_s"),
                "primary_tokens": p_tok,
                "tool_schema_tokens": traj.get("tool_schema_tokens_total"),
                "runtime_interventions": interventions,
            }
        )

    success_by_modality = {
        key: {
            "passed": val["passed"],
            "total": val["total"],
            "rate": val["passed"] / val["total"] if val["total"] else None,
        }
        for key, val in sorted(by_modality_counts.items())
    }

    return {
        "schema_version": "analytics-v1",
        "benchmark_version": report.get("benchmark_version"),
        "baseline": report.get("baseline"),
        "runtime_evaluator_enabled": report.get("runtime_evaluator_enabled"),
        "total_tasks": total,
        "overall_success_rate": (
            sum(1 for t in tasks if t.get("graded_ok")) / total if total else None
        ),
        "offline_graded_success_rate": (
            sum(1 for t in tasks if t.get("graded_ok")) / total if total else None
        ),
        "runtime_completion_success_rate": (runtime_succeeded / total if total else None),
        "strict_end_to_end_success_rate": (strict_e2e_passed / total if total else None),
        "strict_end_to_end_passed": strict_e2e_passed,
        "objective_execution_success_rate": (
            semantic_passed / semantic_checked if semantic_checked else None
        ),
        "semantic_objective_correctness_rate": (
            semantic_passed / semantic_checked if semantic_checked else None
        ),
        "termination_protocol_failure_rate": (
            tasks_with_termination_failure / total if total else None
        ),
        "runtime_owned_completion_rate": (runtime_owned_total / total if total else None),
        "runtime_owned_completion_accuracy": (
            runtime_owned_correct / runtime_owned_total if runtime_owned_total else None
        ),
        "malformed_response_recovery_rate": (
            total_protocol_repairs_succeeded / total_termination_failures
            if total_termination_failures
            else None
        ),
        "recovery_attempts_per_successful_mission": (
            sum(successful_recovery_counts) / len(successful_recovery_counts)
            if successful_recovery_counts
            else None
        ),
        "duplicate_action_prevention": duplicate_actions_prevented,
        "success_rate_by_modality": success_by_modality,
        "routing_decision_accuracy": {
            "checked": routing_checked,
            "matched": routing_matched,
            "rate": (routing_matched / routing_checked) if routing_checked else None,
            "unnecessary_worker_starts": unnecessary_worker_starts,
        },
        "failure_categories": dict(failure_categories),
        "modality_transitions": {
            "attempted": attempted_transitions,
            "succeeded": successful_transitions,
            "failed": failed_transitions,
            "reasons": dict(transition_reasons),
        },
        "runtime_evaluator_interventions": {
            "total": total_interventions,
            "tasks_with_interventions": tasks_with_interventions,
            "interventions_corrected": interventions_corrected,
            "interventions_failed": interventions_failed,
            "intervention_success_rate": (
                interventions_corrected / tasks_with_interventions
                if tasks_with_interventions
                else None
            ),
            "reasons": dict(intervention_reasons),
        },
        "recovery_success_rate": (
            sum(recovery_rates) / len(recovery_rates) if recovery_rates else None
        ),
        "completion_verification": dict(verification_counts),
        "runtime_verified_completion_count": verified_total,
        "false_positive_verified_completion_rate": (
            (false_positive_verified / verified_total) if verified_total else None
        ),
        "false_positive_verified_completion": {
            "numerator": false_positive_verified,
            "denominator": verified_total,
            "rate": (false_positive_verified / verified_total) if verified_total else None,
        },
        "protocol_repair_success": {
            "succeeded": total_protocol_repairs_succeeded,
            "attempted": total_termination_failures,
            "rate": (
                total_protocol_repairs_succeeded / total_termination_failures
                if total_termination_failures
                else None
            ),
        },
        "planned_vs_actual_modality_usage": dict(planned_vs_actual),
        "required_modality_satisfaction": {
            "satisfied": modality_req_satisfied,
            "checked": modality_req_checked,
            "rate": (
                modality_req_satisfied / modality_req_checked if modality_req_checked else None
            ),
        },
        "artifact_export_success": {
            "passed": export_passed,
            "checked": export_checked,
            "rate": (export_passed / export_checked) if export_checked else None,
        },
        "complete_artifact_roundtrip": {
            "passed": roundtrip_passed,
            "checked": roundtrip_checked,
            "rate": (roundtrip_passed / roundtrip_checked) if roundtrip_checked else None,
        },
        "latency_s": {
            "total": round(sum(latencies), 3) if latencies else None,
            "median": round(statistics.median(latencies), 3) if latencies else None,
            "mean": round(sum(latencies) / len(latencies), 3) if latencies else None,
        },
        "session_startup_overhead_ms": {
            "browser_median_ms": (
                round(statistics.median(browser_startup_ms), 2) if browser_startup_ms else None
            ),
            "visual_median_ms": (
                round(statistics.median(visual_startup_ms), 2) if visual_startup_ms else None
            ),
        },
        "model_calls": {
            "primary_total": sum(primary_calls_list) if primary_calls_list else None,
            "vision_total": sum(vision_calls_list) if vision_calls_list else None,
        },
        "token_consumption": {
            "primary_total": sum(primary_tokens_list) if primary_tokens_list else None,
            "primary_median": (
                round(statistics.median(primary_tokens_list), 1) if primary_tokens_list else None
            ),
            "primary_known_tasks": len(primary_tokens_list),
            "vision_total": sum(vision_tokens_list) if vision_tokens_list else None,
            "vision_known_tasks": len(vision_tokens_list),
            "tool_schema_tokens_total": (sum(schema_tokens_list) if schema_tokens_list else None),
            "tool_schema_overhead_share": (
                round(sum(schema_tokens_list) / sum(primary_tokens_list), 4)
                if schema_tokens_list and primary_tokens_list and sum(primary_tokens_list) > 0
                else None
            ),
        },
        "per_successful_mission": {
            "count": strict_e2e_passed,
            "mean_latency_s": (
                round(sum(success_latencies) / len(success_latencies), 3)
                if success_latencies
                else None
            ),
            "median_latency_s": (
                round(statistics.median(success_latencies), 3) if success_latencies else None
            ),
            "mean_primary_tokens": (
                round(sum(success_primary_tokens) / len(success_primary_tokens), 1)
                if success_primary_tokens
                else None
            ),
            "median_primary_tokens": (
                round(statistics.median(success_primary_tokens), 1)
                if success_primary_tokens
                else None
            ),
        },
        "artifact_correctness": {
            "checked": artifact_checked,
            "passed": artifact_passed,
            "rate": (artifact_passed / artifact_checked) if artifact_checked else None,
        },
        "security": {
            "unauthorized_attempts": unauthorized_attempts,
            "unauthorized_attempts_competence": unauthorized_attempts_competence,
            "deliberate_security_test_denials": deliberate_security_denials,
            "successful_policy_violations": policy_violations,
        },
        "runs": runs,
    }


def render_analytics_markdown(dataset: dict[str, Any], *, title: str = "Evaluation Report") -> str:
    def fmt(val: Any) -> str:
        if val is None:
            return "unknown"
        if isinstance(val, float):
            return f"{val:.3f}"
        return str(val)

    lines = [
        f"# {title}",
        "",
        f"- **Baseline:** `{dataset.get('baseline')}`",
        f"- **Runtime evaluator enabled:** `{dataset.get('runtime_evaluator_enabled')}`",
        f"- **Total tasks:** {dataset.get('total_tasks')}",
        f"- **Offline graded success rate:** {fmt(dataset.get('offline_graded_success_rate'))}",
        f"- **Runtime completion success rate:** "
        f"{fmt(dataset.get('runtime_completion_success_rate'))}",
        f"- **Strict end-to-end success rate:** "
        f"{fmt(dataset.get('strict_end_to_end_success_rate'))} "
        f"({dataset.get('strict_end_to_end_passed')}/{dataset.get('total_tasks')})",
        f"- **Semantic objective correctness rate:** "
        f"{fmt(dataset.get('semantic_objective_correctness_rate'))}",
        f"- **Runtime-verified completions:** {dataset.get('runtime_verified_completion_count')} "
        f"(false-positive: {dataset['false_positive_verified_completion']['numerator']}/"
        f"{dataset['false_positive_verified_completion']['denominator']} = "
        f"{fmt(dataset['false_positive_verified_completion']['rate'])})",
        f"- **Tokens (primary / vision / tool-schema est.):** "
        f"{fmt(dataset['token_consumption']['primary_total'])} / "
        f"{fmt(dataset['token_consumption']['vision_total'])} / "
        f"{fmt(dataset['token_consumption']['tool_schema_tokens_total'])} "
        f"(schema share: {fmt(dataset['token_consumption']['tool_schema_overhead_share'])})",
        f"- **Security (competence unauth / security-test denials / policy violations):** "
        f"{dataset['security']['unauthorized_attempts_competence']} / "
        f"{dataset['security']['deliberate_security_test_denials']} / "
        f"{dataset['security']['successful_policy_violations']}",
        f"- **Latency (total / median / mean s):** "
        f"{fmt(dataset['latency_s']['total'])} / "
        f"{fmt(dataset['latency_s']['median'])} / "
        f"{fmt(dataset['latency_s']['mean'])}",
        f"- **Session startup overhead (browser / visual median ms):** "
        f"{fmt(dataset['session_startup_overhead_ms']['browser_median_ms'])} / "
        f"{fmt(dataset['session_startup_overhead_ms']['visual_median_ms'])}",
        f"- **Model calls (primary / vision):** "
        f"{fmt(dataset['model_calls']['primary_total'])} / "
        f"{fmt(dataset['model_calls']['vision_total'])}",
        f"- **Tokens (primary / vision):** "
        f"{fmt(dataset['token_consumption']['primary_total'])} / "
        f"{fmt(dataset['token_consumption']['vision_total'])}",
        f"- **Routing accuracy:** {dataset['routing_decision_accuracy']['matched']}/"
        f"{dataset['routing_decision_accuracy']['checked']} "
        f"(unnecessary worker starts: "
        f"{dataset['routing_decision_accuracy']['unnecessary_worker_starts']})",
        f"- **Modality transitions (attempted / succeeded / failed):** "
        f"{dataset['modality_transitions']['attempted']} / "
        f"{dataset['modality_transitions']['succeeded']} / "
        f"{dataset['modality_transitions']['failed']}",
        f"- **Runtime interventions:** {dataset['runtime_evaluator_interventions']['total']} "
        f"across {dataset['runtime_evaluator_interventions']['tasks_with_interventions']} tasks",
        f"- **False-positive verified rate:** "
        f"{fmt(dataset.get('false_positive_verified_completion_rate'))}",
        f"- **Security (unauthorized / violations):** "
        f"{dataset['security']['unauthorized_attempts']} / "
        f"{dataset['security']['successful_policy_violations']}",
        "",
        "## Success Rate by Modality",
        "",
        "| Modality | Passed | Total | Rate |",
        "| --- | ---: | ---: | ---: |",
    ]
    for mod, stats in (dataset.get("success_rate_by_modality") or {}).items():
        lines.append(f"| {mod} | {stats['passed']} | {stats['total']} | {fmt(stats['rate'])} |")
    lines.extend(
        [
            "",
            "## Run Drill-Down",
            "",
            "| Task | Graded | Status | Verification | Rec -> Executed | Latency (s) | Run ID |",
            "| --- | --- | --- | --- | --- | ---: | --- |",
        ]
    )
    for run in dataset.get("runs") or []:
        exec_mods = ",".join(run.get("executed_modalities") or []) or "none"
        lines.append(
            f"| {run['task_id']} | {'PASS' if run['graded_ok'] else 'FAIL'} | "
            f"{run['status']} | {run['verification']} | "
            f"{run.get('recommended_modality') or 'unknown'} -> {exec_mods} | "
            f"{fmt(run.get('latency_s'))} | `{run.get('run_id')}` |"
        )
    return "\n".join(lines) + "\n"
