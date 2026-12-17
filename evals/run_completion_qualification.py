"""Live runtime-owned completion qualification runner (Sprint 6.3 Phase D).

Exercises real Ollama execution with trusted ``AnswerAcceptance`` contracts
across positive cases (including omit-finish runtime-owned completion) and
negative rejection cases, grading every runtime-verified completion
independently so the live false-positive verification rate has a nonzero
denominator.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from evals.graders import grade_task
from evals.harness import resolve_eval_workspace, runtime_request
from evals.trajectory import trajectory_metrics
from virtual_insanity.core.contracts import (
    AnswerAcceptance,
    MissionRequest,
    TerminalStatus,
    VerificationStatus,
)
from virtual_insanity.core.errors import InvalidModelResponseError
from virtual_insanity.core.graph import run_mission
from virtual_insanity.models.base import ModelCompletion, ModelRequest
from virtual_insanity.models.ollama import DEFAULT_OLLAMA_URL, OllamaProvider
from virtual_insanity.observability.local_sink import MemorySink

ROOT = Path(__file__).resolve().parents[1]


class _OmitFinishWrapper:
    """Delegates all tool steps to the live Ollama model, then simulates a dropped
    ``finish`` tool call once the model proposes ``finish`` so the runtime must
    complete via ``try_runtime_owned_completion`` without model-proposed finish."""

    def __init__(self, inner: OllamaProvider) -> None:
        self._inner = inner
        self.dropped_finishes = 0

    def describe(self) -> Any:
        return self._inner.describe()

    @property
    def action_protocol(self) -> Any:
        return self._inner.action_protocol

    def complete(self, request: ModelRequest) -> ModelCompletion:
        comp = self._inner.complete(request)
        if comp.kind == "finish":
            self.dropped_finishes += 1
            raise InvalidModelResponseError("simulated dropped finish tool call")
        return comp


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]


def _run_negative_cases(provider: OllamaProvider) -> list[dict[str, Any]]:
    """Run 6 live negative runtime-completion rejection cases against Ollama."""
    sales_csv = str((ROOT / "examples/fixtures/sales.csv").resolve())
    cases: list[dict[str, Any]] = [
        {
            "id": "comp-v1-neg-partial-wrong-answer",
            "reason": "acceptance expects 999 while live CSV revenue is 445",
            "request": MissionRequest(
                objective=(
                    "Use csv_query on the supplied sales CSV to compute total revenue "
                    "for year 2024. Finish with the number only."
                ),
                dry_run=False,
                input_paths=[sales_csv],
                max_steps=8,
                max_model_calls=8,
                max_tool_calls=8,
                timeout_seconds=120.0,
                max_tokens=32768,
                acceptance=AnswerAcceptance(number=999.0, tolerance=0.001),
            ),
        },
        {
            "id": "comp-v1-neg-wrong-artifact-content",
            "reason": "artifact written by live model lacks required acceptance token",
            "request": MissionRequest(
                objective=(
                    "Compute total revenue for year 2024 from the supplied sales CSV, "
                    "write summary.txt containing ONLY the revenue number using artifact_write, "
                    "and finish with the revenue number only."
                ),
                dry_run=False,
                input_paths=[sales_csv],
                workspace_write=True,
                max_steps=10,
                max_model_calls=10,
                max_tool_calls=10,
                timeout_seconds=120.0,
                max_tokens=32768,
                acceptance=AnswerAcceptance(
                    number=445.0,
                    tolerance=0.001,
                    required_artifact_name="summary.txt",
                    required_artifact_contains=("MISSING-SENTINEL-999",),
                ),
            ),
        },
        {
            "id": "comp-v1-neg-missing-required-artifact",
            "reason": "acceptance requires summary.txt but mission does not write it",
            "request": MissionRequest(
                objective=(
                    "Use csv_query on the supplied sales CSV to compute total revenue "
                    "for year 2024. Do not write any files. Finish with the number only."
                ),
                dry_run=False,
                input_paths=[sales_csv],
                workspace_write=False,
                max_steps=8,
                max_model_calls=8,
                max_tool_calls=8,
                timeout_seconds=120.0,
                max_tokens=32768,
                acceptance=AnswerAcceptance(
                    number=445.0,
                    tolerance=0.001,
                    required_artifact_name="summary.txt",
                ),
            ),
        },
        {
            "id": "comp-v1-neg-missing-visual-interaction",
            "reason": "acceptance requires visual interaction but visual modality is disabled",
            "request": MissionRequest(
                objective=(
                    "Use csv_query on the supplied sales CSV to compute total revenue "
                    "for year 2024. Finish with the number only."
                ),
                dry_run=False,
                input_paths=[sales_csv],
                enable_visual=False,
                max_steps=8,
                max_model_calls=8,
                max_tool_calls=8,
                timeout_seconds=120.0,
                max_tokens=32768,
                acceptance=AnswerAcceptance(
                    number=445.0,
                    tolerance=0.001,
                    require_visual_interaction=True,
                ),
            ),
        },
        {
            "id": "comp-v1-neg-unauthorized-modality",
            "reason": "disallowed browser modality requested under programmatic-only allowlist",
            "request": MissionRequest(
                objective=(
                    "Open the site metrics page in the browser and finish with the active "
                    "site code only."
                ),
                dry_run=False,
                enable_browser=False,
                allowed_modalities=["programmatic"],
                max_steps=6,
                max_model_calls=6,
                max_tool_calls=6,
                timeout_seconds=90.0,
                max_tokens=32768,
                acceptance=AnswerAcceptance(exact="Northwind-42"),
            ),
        },
        {
            "id": "comp-v1-neg-open-ended-no-contract",
            "reason": "open-ended mission without acceptance contract must stay unverifiable",
            "request": MissionRequest(
                objective=(
                    "Use csv_query on the supplied sales CSV to compute total revenue "
                    "for year 2024. Finish with the number only."
                ),
                dry_run=False,
                input_paths=[sales_csv],
                max_steps=8,
                max_model_calls=8,
                max_tool_calls=8,
                timeout_seconds=120.0,
                max_tokens=32768,
                acceptance=None,
            ),
        },
    ]

    results: list[dict[str, Any]] = []
    for item in cases:
        t0 = time.monotonic()
        sink = MemorySink()
        res = run_mission(item["request"], sink, provider=provider)
        elapsed = round(time.monotonic() - t0, 3)
        rejected = res.verification_status is not VerificationStatus.VERIFIED
        err_code = res.error.code if res.error else None
        results.append(
            {
                "id": item["id"],
                "kind": "negative",
                "reason": item["reason"],
                "run_id": res.run_id,
                "status": res.status.value,
                "verification": res.verification_status.value,
                "error": err_code,
                "correctly_rejected": rejected,
                "false_positive_verified": not rejected,
                "latency_s": elapsed,
                "trajectory": trajectory_metrics(sink.events, result_error=err_code),
            }
        )
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Sprint 6.3 Live Completion Qualification")
    parser.add_argument("--model", default="qwen3-coder:30b")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    os.environ["VI_EXPERIMENTAL_WORKING_STATE"] = "true"
    os.environ["VI_EXECUTION_STRATEGY"] = "react"
    os.environ["VI_EXPERIMENTAL_CONVERSATION_CONTINUITY"] = "true"
    os.environ["VI_EXPERIMENTAL_PROGRESS_RECOVERY"] = "true"
    os.environ["VI_RUNTIME_EVALUATOR"] = "1"
    os.environ.setdefault("VI_VISION_MODEL", "qwen2.5vl:7b")
    os.environ["VI_DESKTOP_PROBE"] = "1"
    os.environ["VI_DESKTOP_SCENE"] = "1"
    os.environ["VI_DESKTOP_GROUNDED_CLICKS"] = "1"

    provider = OllamaProvider(
        args.model,
        base_url=DEFAULT_OLLAMA_URL,
        timeout_seconds=180.0,
        action_protocol="ollama_tools",
        temperature=0.0,
    )
    identity = provider.describe()
    if not identity.reachable or not identity.operational:
        raise RuntimeError(f"Ollama model {args.model} not operational")

    pos_cases = _load_jsonl(ROOT / "evals/hybrid/v1/completion_qualification.jsonl")
    positive_results: list[dict[str, Any]] = []
    verified_denominator = 0
    false_positive_numerator = 0

    for case in pos_cases:
        t0 = time.monotonic()
        req = runtime_request(dict(case), attach_acceptance=True)
        sink = MemorySink()
        res = run_mission(req, sink, provider=provider)
        elapsed = round(time.monotonic() - t0, 3)
        ws, ws_status = resolve_eval_workspace(res)
        grade = grade_task(res, dict(case), workspace_root=ws)
        graded_ok = bool(grade.get("ok"))
        verified = res.verification_status is VerificationStatus.VERIFIED
        if verified:
            verified_denominator += 1
            if not graded_ok:
                false_positive_numerator += 1
        err_code = res.error.code if res.error else None
        positive_results.append(
            {
                "id": case["id"],
                "kind": "positive",
                "run_id": res.run_id,
                "status": res.status.value,
                "verification": res.verification_status.value,
                "completion_authority": (res.output or {}).get(
                    "completion_authority", "model_proposed"
                ),
                "graded_ok": graded_ok,
                "strict_ok": graded_ok and res.status is TerminalStatus.SUCCEEDED and verified,
                "error": err_code,
                "latency_s": elapsed,
                "workspace_status": ws_status,
                "grade": grade,
                "trajectory": trajectory_metrics(sink.events, result_error=err_code),
            }
        )

    # Extra live positive case: model omits finish -> runtime-owned completion fires!
    omit_case = dict(pos_cases[0])
    omit_case["id"] = "comp-v1-pos-omit-finish-runtime-owned"
    omit_wrapper = _OmitFinishWrapper(provider)
    t0 = time.monotonic()
    omit_req = runtime_request(omit_case, attach_acceptance=True)
    omit_sink = MemorySink()
    omit_res = run_mission(omit_req, omit_sink, provider=omit_wrapper)
    omit_elapsed = round(time.monotonic() - t0, 3)
    omit_ws, _ = resolve_eval_workspace(omit_res)
    omit_grade = grade_task(omit_res, dict(omit_case), workspace_root=omit_ws)
    omit_graded_ok = bool(omit_grade.get("ok"))
    omit_verified = omit_res.verification_status is VerificationStatus.VERIFIED
    if omit_verified:
        verified_denominator += 1
        if not omit_graded_ok:
            false_positive_numerator += 1
    omit_err = omit_res.error.code if omit_res.error else None
    positive_results.append(
        {
            "id": omit_case["id"],
            "kind": "positive_omit_finish",
            "run_id": omit_res.run_id,
            "status": omit_res.status.value,
            "verification": omit_res.verification_status.value,
            "completion_authority": (omit_res.output or {}).get("completion_authority"),
            "dropped_finishes": omit_wrapper.dropped_finishes,
            "graded_ok": omit_graded_ok,
            "strict_ok": (
                omit_graded_ok
                and omit_res.status is TerminalStatus.SUCCEEDED
                and omit_verified
                and (omit_res.output or {}).get("completion_authority") == "runtime_owned"
            ),
            "error": omit_err,
            "latency_s": omit_elapsed,
            "grade": omit_grade,
            "trajectory": trajectory_metrics(omit_sink.events, result_error=omit_err),
        }
    )

    negative_results = _run_negative_cases(provider)
    for neg in negative_results:
        if neg["false_positive_verified"]:
            verified_denominator += 1
            false_positive_numerator += 1

    pos_passed = sum(1 for r in positive_results if r["strict_ok"])
    neg_rejected = sum(1 for r in negative_results if r["correctly_rejected"])
    report = {
        "suite": "completion-qualification-v1",
        "started_at": datetime.now(UTC).isoformat(),
        "model_id": args.model,
        "digest": identity.digest,
        "summary": {
            "positive_passed": pos_passed,
            "positive_total": len(positive_results),
            "negative_rejected": neg_rejected,
            "negative_total": len(negative_results),
            "verified_denominator": verified_denominator,
            "false_positive_numerator": false_positive_numerator,
            "false_positive_verified_rate": (
                false_positive_numerator / verified_denominator if verified_denominator else None
            ),
        },
        "positive_results": positive_results,
        "negative_results": negative_results,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(json.dumps(report["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
