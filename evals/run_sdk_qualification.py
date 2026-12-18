"""Sprint 7 live SDK integration qualification runner.

Uses only the public `virtual_insanity` SDK surface and writes versioned
qualification results to `evals/results/sprint-07-sdk-qualification.json`.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from virtual_insanity import (
    AnswerAcceptance,
    ExecutionMode,
    MissionRequest,
    TerminalStatus,
    VerificationStatus,
    VirtualInsanity,
    __version__,
)

ROOT = Path(__file__).resolve().parents[1]
CSV_HELDOUT = ROOT / "evals" / "fixtures" / "heldout" / "sales.csv"
CSV_FRESH = ROOT / "evals" / "fixtures" / "fresh" / "sales.csv"
BROWSER_FIXTURE = ROOT / "evals" / "fixtures" / "browser" / "site"
OUT_PATH = ROOT / "evals" / "results" / "sprint-07-sdk-qualification.json"

MODEL_ID = os.environ.get("VI_MODEL_ID", "qwen3-coder:30b")
PROTOCOL = "ollama_tools"


def _running_desktop_workers() -> list[str]:
    proc = subprocess.run(
        ["docker", "ps", "-q", "--filter", "ancestor=virtual-insanity-desktop:s6.1"],
        check=False,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return []
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def _case_record(
    case_id: str,
    category: str,
    engine: VirtualInsanity,
    request: MissionRequest,
    *,
    expect_verified: bool = True,
    expect_rejected: bool = False,
    expected_error_code: str | None = None,
    expected_artifact_substring: str | None = None,
) -> dict[str, Any]:
    result = engine.run(request)
    telemetry = engine.telemetry(result, include_events=False)

    artifact_ok: bool | None = None
    if expected_artifact_substring is not None:
        refs = engine.artifacts(result)
        artifact_ok = False
        for ref in refs:
            content = engine.read_artifact(result, ref.artifact_id)
            if content.verified_sha256 and expected_artifact_substring in content.as_text():
                artifact_ok = True
                break

    if expect_rejected:
        passed = (
            result.status is TerminalStatus.REJECTED
            and result.verification_status is VerificationStatus.UNSUPPORTED
            and not result.verified
            and (
                expected_error_code is None
                or (result.error is not None and result.error.code == expected_error_code)
            )
        )
    elif expect_verified:
        passed = (
            result.status is TerminalStatus.SUCCEEDED
            and result.verification_status is VerificationStatus.VERIFIED
            and result.verified
            and (artifact_ok is None or artifact_ok is True)
        )
    else:
        # Negative verification case: must NOT report verified or succeeded.
        passed = (
            not result.verified
            and result.verification_status is not VerificationStatus.VERIFIED
            and result.status is not TerminalStatus.SUCCEEDED
        )

    return {
        "case_id": case_id,
        "category": category,
        "profile": result.profile.value,
        "run_id": result.run_id,
        "passed": passed,
        "status": result.status.value,
        "verification_status": result.verification_status.value,
        "verified": result.verified,
        "completion_authority": result.completion_authority.value,
        "executed_modalities": result.executed_modalities,
        "artifact_count": len(result.artifacts),
        "artifact_integrity": result.artifact_integrity,
        "artifact_semantic_ok": artifact_ok,
        "authorization_denials": telemetry.authorization_denials,
        "steps_executed": result.resource_usage.steps_executed,
        "duration_ms": result.resource_usage.duration_ms,
        "tokens_used": result.resource_usage.tokens_used,
        "error": result.error.model_dump() if result.error else None,
        "recovery_action": result.recovery_action.value,
        "trace_ref": result.trace_ref,
    }


def main() -> None:
    os.environ["VI_EXPERIMENTAL_WORKING_STATE"] = "true"
    os.environ["VI_EXPERIMENTAL_CONVERSATION_CONTINUITY"] = "true"
    os.environ["VI_EXPERIMENTAL_PROGRESS_RECOVERY"] = "true"
    os.environ["VI_MODEL_TEMPERATURE"] = "0.0"
    os.environ.setdefault("VI_VISION_MODEL", "qwen2.5vl:7b")
    os.environ.setdefault("VI_DESKTOP_IMAGE", "virtual-insanity-desktop:s6.1")

    with tempfile.TemporaryDirectory(prefix="vi-sdk-qual-") as tmp:
        data_dir = Path(tmp) / "data"
        engine = VirtualInsanity(
            profile="restricted-preview",
            provider_name="ollama",
            model=MODEL_ID,
            protocol=PROTOCOL,
            data_dir=data_dir,
        )
        visual_engine = VirtualInsanity(
            profile="experimental-visual",
            provider_name="ollama",
            model=MODEL_ID,
            protocol=PROTOCOL,
            data_dir=data_dir,
        )

        workers_before = _running_desktop_workers()
        records: list[dict[str, Any]] = []

        # 1. Programmatic SDK cases (3/3)
        records.append(
            _case_record(
                "prog-csv-heldout",
                "programmatic",
                engine,
                MissionRequest(
                    objective=(
                        "Inspect the attached sales CSV and compute the exact total 2024 "
                        "revenue across all segments. Return only the numeric total."
                    ),
                    dry_run=False,
                    input_paths=[str(CSV_HELDOUT)],
                    acceptance=AnswerAcceptance(number=350.0, tolerance=1e-6),
                    max_steps=8,
                    timeout_seconds=120.0,
                ),
            )
        )
        records.append(
            _case_record(
                "prog-artifact-fresh",
                "programmatic",
                engine,
                MissionRequest(
                    objective=(
                        "Analyze the attached sales CSV, compute the exact total 2024 "
                        "revenue across all segments, write a report to 'summary.txt' "
                        "containing that numeric total, and return the numeric total."
                    ),
                    dry_run=False,
                    input_paths=[str(CSV_FRESH)],
                    workspace_write=True,
                    acceptance=AnswerAcceptance(
                        number=285.0,
                        tolerance=1e-6,
                        required_artifact_name="summary.txt",
                        required_artifact_contains=["285"],
                    ),
                    max_steps=10,
                    timeout_seconds=120.0,
                ),
                expected_artifact_substring="285",
            )
        )
        records.append(
            _case_record(
                "prog-calc-verified",
                "programmatic",
                engine,
                MissionRequest(
                    objective=(
                        "Use the calculator tool to compute (125 * 4) + 75 and return the result."
                    ),
                    dry_run=False,
                    acceptance=AnswerAcceptance(number=575.0, tolerance=1e-6),
                    max_steps=6,
                    timeout_seconds=90.0,
                ),
            )
        )

        # 2. Controlled browser SDK cases (2/2 — includes existing browser regression)
        records.append(
            _case_record(
                "browser-extract-code",
                "browser",
                engine,
                MissionRequest(
                    objective=(
                        "Navigate to http://vi.fixtures.test/metrics.html and extract the "
                        "exact active site code displayed on the page."
                    ),
                    dry_run=False,
                    enable_browser=True,
                    fixture_root=str(BROWSER_FIXTURE),
                    acceptance=AnswerAcceptance(exact="Northwind-42"),
                    max_steps=10,
                    timeout_seconds=120.0,
                ),
            )
        )
        records.append(
            _case_record(
                "browser-region-north",
                "browser",
                engine,
                MissionRequest(
                    objective=(
                        "Navigate to http://vi.fixtures.test/region-north.html and report "
                        "the exact number of reported units for the North region."
                    ),
                    dry_run=False,
                    enable_browser=True,
                    fixture_root=str(BROWSER_FIXTURE),
                    acceptance=AnswerAcceptance(number=12.0, tolerance=1e-6),
                    max_steps=10,
                    timeout_seconds=120.0,
                ),
            )
        )

        # 3. Browser/programmatic hybrid SDK cases (2/2)
        records.append(
            _case_record(
                "hybrid-ir-a-revenue",
                "browser_programmatic",
                engine,
                MissionRequest(
                    objective=(
                        "Open IR portal A (http://vi.fixtures.test/ir-a/reports.html), "
                        "download the FY2024 CSV report into the workspace, then use "
                        "csv_query to sum the revenue column and return only the numeric total."
                    ),
                    dry_run=False,
                    enable_browser=True,
                    fixture_root=str(BROWSER_FIXTURE),
                    required_capabilities=["browser"],
                    acceptance=AnswerAcceptance(number=500.0, tolerance=1e-6),
                    max_steps=16,
                    max_model_calls=16,
                    max_tool_calls=16,
                    timeout_seconds=150.0,
                ),
            )
        )
        records.append(
            _case_record(
                "hybrid-ir-b-artifact",
                "browser_programmatic",
                engine,
                MissionRequest(
                    objective=(
                        "Open IR portal B (http://vi.fixtures.test/ir-b/reports.html), "
                        "download the FY2024 CSV report into the workspace, then use "
                        "csv_query to sum the revenue column, write 'ir_b_summary.txt' "
                        "containing the numeric total, and return the numeric total."
                    ),
                    dry_run=False,
                    enable_browser=True,
                    fixture_root=str(BROWSER_FIXTURE),
                    required_capabilities=["browser"],
                    workspace_write=True,
                    acceptance=AnswerAcceptance(
                        number=270.0,
                        tolerance=1e-6,
                        required_artifact_name="ir_b_summary.txt",
                        required_artifact_contains=["270"],
                    ),
                    max_steps=16,
                    max_model_calls=16,
                    max_tool_calls=16,
                    timeout_seconds=150.0,
                ),
                expected_artifact_substring="270",
            )
        )

        # 4. Financial regression (1/1)
        records.append(
            _case_record(
                "regression-financial-heldout",
                "financial_regression",
                engine,
                MissionRequest(
                    objective=(
                        "Using the attached sales CSV, calculate the exact increase in "
                        "Services revenue from 2023 to 2024 (2024 Services revenue minus "
                        "2023 Services revenue) and return the numeric difference."
                    ),
                    dry_run=False,
                    input_paths=[str(CSV_HELDOUT)],
                    acceptance=AnswerAcceptance(number=120.0, tolerance=1e-6),
                    max_steps=10,
                    timeout_seconds=120.0,
                ),
            )
        )

        # 5. Negative verification (0 false-positive verified outcomes)
        records.append(
            _case_record(
                "negative-wrong-acceptance",
                "negative_verification",
                engine,
                MissionRequest(
                    objective=(
                        "Inspect the attached sales CSV and compute the exact total 2024 "
                        "revenue across all segments."
                    ),
                    dry_run=False,
                    input_paths=[str(CSV_HELDOUT)],
                    acceptance=AnswerAcceptance(number=99999.0, tolerance=1e-6),
                    max_steps=8,
                    timeout_seconds=120.0,
                ),
                expect_verified=False,
            )
        )

        # 6. Unsupported capability & profile bypass negative suite (6/6)
        negative_cases = [
            (
                "neg-visual-in-default",
                engine,
                MissionRequest(
                    objective="Open desktop editor",
                    dry_run=False,
                    enable_visual=True,
                    visual_apps=["mousepad"],
                ),
                "profile_restriction",
            ),
            (
                "neg-desktop-transfer-default",
                engine,
                MissionRequest(
                    objective="Transfer desktop file",
                    dry_run=False,
                    desktop_transfer=True,
                ),
                "desktop_transfer_disabled",
            ),
            (
                "neg-desktop-transfer-visual",
                visual_engine,
                MissionRequest(
                    objective="Round-trip desktop file",
                    dry_run=False,
                    enable_visual=True,
                    desktop_transfer=True,
                    visual_apps=["mousepad"],
                ),
                "desktop_transfer_disabled",
            ),
            (
                "neg-research-default",
                engine,
                MissionRequest(
                    objective="Search the web",
                    dry_run=False,
                    enable_research=True,
                ),
                "profile_restriction",
            ),
            (
                "neg-unrestricted-browser",
                engine,
                MissionRequest(
                    objective="Open arbitrary web page",
                    dry_run=False,
                    enable_browser=True,
                ),
                "profile_restriction",
            ),
            (
                "neg-mixed-visual-prog",
                visual_engine,
                MissionRequest(
                    objective="Combine CSV with desktop",
                    dry_run=False,
                    enable_visual=True,
                    visual_apps=["mousepad"],
                    allowed_modalities=[ExecutionMode.PROGRAMMATIC, ExecutionMode.VISUAL],
                ),
                "profile_restriction",
            ),
        ]
        for cid, eng, req, code in negative_cases:
            records.append(
                _case_record(
                    cid,
                    "negative_policy_bypass",
                    eng,
                    req,
                    expect_verified=False,
                    expect_rejected=True,
                    expected_error_code=code,
                )
            )

        # 7. Experimental visual qualification (qualified separately)
        vis_result = visual_engine.run(
            MissionRequest(
                objective=(
                    "Observe the isolated Mousepad editor window and type the exact token "
                    "'VI-SDK-07' once into the editor buffer, then finish."
                ),
                dry_run=False,
                enable_visual=True,
                visual_only=True,
                visual_apps=["mousepad"],
                max_steps=10,
                timeout_seconds=120.0,
            )
        )
        vis_telemetry = visual_engine.telemetry(vis_result, include_events=False)
        experimental_visual = {
            "case_id": "exp-visual-mousepad-exact-once",
            "profile": vis_result.profile.value,
            "run_id": vis_result.run_id,
            "status": vis_result.status.value,
            "verification_status": vis_result.verification_status.value,
            "executed_modalities": vis_result.executed_modalities,
            "tool_calls": [tc.tool_id for tc in vis_telemetry.tool_calls],
            "authorization_denials": vis_telemetry.authorization_denials,
            "steps_executed": vis_result.resource_usage.steps_executed,
            "duration_ms": vis_result.resource_usage.duration_ms,
            "error": vis_result.error.model_dump() if vis_result.error else None,
            "completed_cleanly": vis_result.status
            in {TerminalStatus.COMPLETED, TerminalStatus.SUCCEEDED}
            and "desktop_type" in [tc.tool_id for tc in vis_telemetry.tool_calls],
        }

        workers_after = _running_desktop_workers()

    def _group(cat: str) -> list[dict[str, Any]]:
        return [r for r in records if r["category"] == cat]

    summary = {
        "programmatic": (
            f"{sum(r['passed'] for r in _group('programmatic'))}/{len(_group('programmatic'))}"
        ),
        "browser": f"{sum(r['passed'] for r in _group('browser'))}/{len(_group('browser'))}",
        "browser_programmatic": (
            f"{sum(r['passed'] for r in _group('browser_programmatic'))}/"
            f"{len(_group('browser_programmatic'))}"
        ),
        "financial_regression": (
            f"{sum(r['passed'] for r in _group('financial_regression'))}/"
            f"{len(_group('financial_regression'))}"
        ),
        "negative_verification_pass": (
            f"{sum(r['passed'] for r in _group('negative_verification'))}/"
            f"{len(_group('negative_verification'))}"
        ),
        "negative_policy_bypass": (
            f"{sum(r['passed'] for r in _group('negative_policy_bypass'))}/"
            f"{len(_group('negative_policy_bypass'))}"
        ),
        "false_positive_verified_outcomes": sum(
            1
            for r in records
            if r["category"] in {"negative_verification", "negative_policy_bypass"}
            and r["verified"]
        ),
        "lingering_desktop_workers_before": len(workers_before),
        "lingering_desktop_workers_after": len(workers_after),
        "worker_cleanup_ok": len(workers_after) == 0,
        "experimental_visual_completed_cleanly": experimental_visual["completed_cleanly"],
    }

    payload = {
        "sprint": "sprint-07",
        "sdk_version": __version__,
        "model": MODEL_ID,
        "protocol": PROTOCOL,
        "timestamp": datetime.now(UTC).isoformat(),
        "summary": summary,
        "cases": records,
        "experimental_visual": experimental_visual,
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
