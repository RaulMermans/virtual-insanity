"""Official course GAIA runner. Assessment is separate from submission."""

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

from virtual_insanity.core.contracts import MissionRequest, OutputContract
from virtual_insanity.core.errors import ConfigurationError, VirtualInsanityError
from virtual_insanity.core.graph import run_mission
from virtual_insanity.gaia.attachments import fetch_attachment
from virtual_insanity.gaia.client import (
    OFFICIAL_SPACE_SOURCE,
    build_submission_preview,
    fetch_questions,
    preview_content_hash,
    submit_answers,
    validate_submission_preview,
)
from virtual_insanity.gaia.fingerprint import (
    FROZEN_BUDGETS,
    configuration_payload,
    fingerprint_hex,
)
from virtual_insanity.models.ollama import DEFAULT_OLLAMA_URL, PROMPT_VERSION, OllamaProvider
from virtual_insanity.observability.events import EventType
from virtual_insanity.observability.local_sink import MemorySink
from virtual_insanity.profiles import QUALIFIED_DIGEST, apply_profile_env, load_execution_profile
from virtual_insanity.workspace import ALLOWED_SUFFIXES

_SAFE_NAME = __import__("re").compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def _stage_file(task_id: str, filename: str, data: bytes, data_dir: Path) -> str:
    name = Path(filename).name
    if not _SAFE_NAME.fullmatch(name):
        suffix = Path(name).suffix.lower() if Path(name).suffix else ".bin"
        name = f"attachment{suffix}"
    dest_dir = data_dir / "gaia" / "files" / task_id
    dest_dir.mkdir(parents=True, exist_ok=True)
    path = dest_dir / name
    path.write_bytes(data)
    return str(path)


def _mission_telemetry(sink: MemorySink, run_id: str | None) -> dict[str, object]:
    empty = {
        "tool_calls": 0,
        "tool_ids": [],
        "authorization_denials": 0,
        "model_calls": 0,
        "tokens_used": None,
        "tokens_known": False,
        "recovery_classes": [],
        "tool_failure_classes": [],
        "denied_tool_ids": [],
        "runtime_interventions": 0,
        "tool_schema_tokens": None,
    }
    if not run_id:
        return empty
    tool_ids: list[str] = []
    denials = 0
    model_calls = 0
    tokens_used: int | None = None
    tokens_known = False
    recovery_classes: list[str] = []
    tool_failure_classes: list[str] = []
    denied_tool_ids: list[str] = []
    interventions = 0
    schema_tokens: int | None = None
    for event in sink.events:
        if event.run_id != run_id:
            continue
        if event.tool_schema_tokens is not None:
            schema_tokens = max(schema_tokens or 0, event.tool_schema_tokens)
        if event.event_type is EventType.AUTH_DECISION and event.decision == "deny":
            denials += 1
            denied_tool_ids.append(event.tool_id or "unknown")
        elif event.event_type is EventType.RECOVERY:
            recovery_classes.append(event.error_class or "unknown")
        elif event.event_type is EventType.RUNTIME_INTERVENTION:
            interventions += 1
        elif event.event_type in {EventType.TOOL_COMPLETED, EventType.TOOL_FAILED}:
            if event.tool_id:
                tool_ids.append(event.tool_id)
            if event.event_type is EventType.TOOL_FAILED:
                tool_failure_classes.append(f"{event.tool_id}:{event.error_class or 'unknown'}")
        elif event.event_type in {EventType.MODEL_COMPLETED, EventType.MODEL_FAILED}:
            model_calls += 1
        elif (
            event.event_type is EventType.BUDGET
            and event.budget_name == "tokens"
            and event.budget_usage_known
            and event.budget_used is not None
        ):
            tokens_known = True
            tokens_used = max(tokens_used or 0, event.budget_used)
    return {
        "tool_calls": len(tool_ids),
        "tool_ids": tool_ids,
        "authorization_denials": denials,
        "model_calls": model_calls,
        "tokens_used": tokens_used,
        "tokens_known": tokens_known,
        "recovery_classes": recovery_classes,
        "tool_failure_classes": tool_failure_classes,
        "denied_tool_ids": denied_tool_ids,
        "runtime_interventions": interventions,
        "tool_schema_tokens": schema_tokens,
    }


def _classify(row: dict[str, object]) -> str:
    status = str(row.get("attachment_status") or "")
    if status == "unsupported":
        return "unsupported_media"
    if row.get("file_error") or status == "failed":
        return "missing_attachment"
    if str(row.get("submitted_answer") or "").strip():
        return "completed_answer"
    err = str(row.get("error") or "")
    if err in {"unsupported_or_unverified", "capability_unavailable"}:
        return "unsupported_media"
    if err == "recovery_exhausted":
        return "recovery_exhaustion"
    if err == "insufficient_evidence":
        return "insufficient_evidence"
    if err == "budget_exceeded":
        return "recovery_exhaustion"
    evidence = row.get("evidence") or []
    if isinstance(evidence, list) and not evidence:
        return "insufficient_evidence"
    return "infrastructure_or_runtime"


def _submit_only(
    preview_path: Path,
    *,
    approve: bool,
    expected_hash: str,
    expected_username: str,
    expected_agent_code: str,
) -> dict[str, object]:
    preview = json.loads(preview_path.read_text(encoding="utf-8"))
    sidecar = preview_path.with_name("run-config.json")
    receipt_path = preview_path.with_name("submission-receipt.json")
    config = json.loads(sidecar.read_text(encoding="utf-8")) if sidecar.is_file() else {}
    answers = preview.get("answers") or []
    nonempty = sum(1 for item in answers if str(item.get("submitted_answer") or "").strip())
    report = {
        "mode": "submit-only",
        "preview": str(preview_path),
        "fingerprint": config.get("fingerprint"),
        "task_count": len(answers),
        "answer_coverage": nonempty,
        "agent_code": preview.get("agent_code"),
        "username": preview.get("username"),
        "submitted": False,
        "note": "submit-only does not execute missions or rewrite answers",
    }
    if receipt_path.is_file() or config.get("submitted") is True:
        raise ConfigurationError("duplicate GAIA submission refused")
    if not approve:
        report["blocked"] = "operator approval required; scoring endpoint not called"
        return report
    if not expected_hash.strip() or not expected_username.strip():
        raise ConfigurationError(
            "submit-only requires independently supplied --expected-hash and --expected-username"
        )
    official_ids = [item.task_id for item in fetch_questions()]
    parsed = build_submission_preview(
        username=str(preview.get("username") or ""),
        agent_code=str(preview.get("agent_code") or ""),
        answers=list(answers),
    )
    validate_submission_preview(
        parsed,
        fingerprint=str(config.get("fingerprint") or ""),
        expected_hash=expected_hash,
        expected_username=expected_username,
        expected_agent_code=expected_agent_code,
        expected_task_ids=official_ids,
    )
    report["preview_hash"] = expected_hash
    score_response = submit_answers(parsed, approved=True)
    report["score_response"] = score_response
    report["submitted"] = True
    receipt = {
        "submitted": True,
        "submitted_at": datetime.now(UTC).isoformat(),
        "preview_hash": expected_hash,
        "username": expected_username,
        "agent_code": expected_agent_code,
        "fingerprint": str(config.get("fingerprint") or ""),
        "score_response": score_response,
    }
    receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    if sidecar.is_file():
        config["submitted"] = True
        sidecar.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--profile", type=Path, default=ROOT / "evals/profiles/qualified-react.json"
    )
    parser.add_argument("--username", default="")
    parser.add_argument(
        "--agent-code",
        default=OFFICIAL_SPACE_SOURCE,
    )
    parser.add_argument("--expected-hash", default="")
    parser.add_argument("--expected-username", default="")
    parser.add_argument(
        "--submit",
        action="store_true",
        help="Deprecated combined path; refused. Use --submit-only.",
    )
    parser.add_argument("--submit-only", action="store_true")
    parser.add_argument("--preview", type=Path, default=None)
    parser.add_argument("--approve", action="store_true")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--task-id", action="append")
    parser.add_argument(
        "--attachment-source",
        choices=("scoring", "hf-hub", "auto"),
        default=None,
        help="auto uses scoring then authorized Hub attachments; never loads answer tables",
    )
    parser.add_argument("--vision-model", default="")
    args = parser.parse_args()
    if args.attachment_source:
        os.environ["VI_GAIA_ATTACHMENT_SOURCE"] = args.attachment_source
    if args.vision_model.strip():
        os.environ["VI_VISION_MODEL"] = args.vision_model.strip()
    if args.submit:
        raise ConfigurationError("combined --submit is disabled; generate a run then --submit-only")
    if args.submit_only:
        if args.preview is None:
            raise ConfigurationError("--submit-only requires --preview")
        payload = _submit_only(
            args.preview,
            approve=args.approve,
            expected_hash=args.expected_hash,
            expected_username=args.expected_username,
            expected_agent_code=args.agent_code,
        )
        json.dump(payload, sys.stdout, indent=2)
        sys.stdout.write("\n")
        return 0
    profile = load_execution_profile(args.profile)
    for key, value in apply_profile_env(profile).items():
        os.environ[key] = value
    from virtual_insanity.config import load_settings

    settings = load_settings()
    provider = OllamaProvider(
        profile.model,
        base_url=DEFAULT_OLLAMA_URL,
        timeout_seconds=240.0,
        action_protocol=profile.protocol,
        temperature=profile.temperature,
    )
    identity = provider.describe()
    config = configuration_payload(profile, identity)
    fingerprint = fingerprint_hex(config)
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "-" + fingerprint[:8]
    run_dir = settings.resolved_data_dir() / "gaia" / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    manifest_path = run_dir / "manifest.json"
    preview_path = run_dir / "submission-preview.json"
    config_path = run_dir / "run-config.json"
    official_questions = fetch_questions()
    questions = list(official_questions)
    config_path.write_text(
        json.dumps(
            {
                "fingerprint": fingerprint,
                "official_task_ids": [item.task_id for item in official_questions],
                "config": config,
                "submitted": False,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    if args.task_id:
        wanted = set(args.task_id)
        questions = [item for item in questions if item.task_id in wanted]
    if args.limit:
        questions = questions[: args.limit]
    manifest: dict[str, object] = {
        "fingerprint": fingerprint,
        "prompt_version": PROMPT_VERSION,
        "model_digest": identity.digest,
        "digest_matches_qualified": identity.digest == QUALIFIED_DIGEST,
        "profile": profile.model_dump(),
        "started_at": datetime.now(UTC).isoformat(),
        "tasks": {},
    }
    answers: list[dict[str, str]] = []
    ingested = 0
    supported_attachments = 0
    executed = 0
    nonempty = 0
    denial_total = 0
    tool_call_total = 0
    token_total = 0
    tokens_known = True
    started_monotonic = time.monotonic()
    for question in questions:
        ingested += 1
        inputs: list[str] = []
        file_error = None
        attachment_status = "none"
        attachment_meta: dict[str, object] | None = None
        if question.file_name:
            try:
                fetched = fetch_attachment(
                    question.task_id,
                    question.file_name,
                    timeout_seconds=60.0,
                )
                staged = _stage_file(
                    question.task_id,
                    question.file_name,
                    fetched.data,
                    settings.resolved_data_dir(),
                )
                suffix = Path(staged).suffix.lower()
                if suffix not in ALLOWED_SUFFIXES:
                    file_error = "unsupported_attachment"
                    attachment_status = "unsupported"
                else:
                    inputs = [staged]
                    supported_attachments += 1
                    attachment_status = "ingested"
                    attachment_meta = {
                        "source": fetched.source,
                        "repo_path": fetched.repo_path,
                        "revision": fetched.revision,
                        "sha256": fetched.sha256,
                        "size_bytes": fetched.size_bytes,
                    }
            except Exception as exc:
                file_error = type(exc).__name__
                attachment_status = "failed"
        if file_error:
            row = {
                "task_id": question.task_id,
                "run_id": None,
                "submitted_answer": "",
                "file_name": question.file_name,
                "file_error": file_error,
                "attachment_status": attachment_status,
                "attachment": attachment_meta,
                "status": "attachment_blocked",
                "failure_class": "attachment_blocked",
                "error": file_error,
                "latency_s": 0.0,
                "steps": 0,
                "evidence": [],
                "tool_calls": 0,
                "tool_ids": [],
                "authorization_denials": 0,
                "model_calls": 0,
                "tokens_used": None,
                "tokens_known": False,
            }
            tasks = manifest["tasks"]
            assert isinstance(tasks, dict)
            tasks[question.task_id] = row
            answers.append({"task_id": question.task_id, "submitted_answer": ""})
            manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
            continue
        objective = (
            "Answer the following question using authorized research tools and workspace files. "
            "Return only the exact answer with no prefix. "
            "If the evidence stays incomplete, still put your single best answer in "
            "finish.answer and keep the honest disposition. "
            f"Question: {question.question}"
        )
        request = MissionRequest(
            objective=objective,
            dry_run=False,
            enable_research=True,
            input_paths=inputs,
            max_steps=int(FROZEN_BUDGETS["max_steps"]),
            max_model_calls=int(FROZEN_BUDGETS["max_model_calls"]),
            max_tool_calls=int(FROZEN_BUDGETS["max_tool_calls"]),
            timeout_seconds=float(FROZEN_BUDGETS["timeout_seconds"]),
            max_tokens=int(FROZEN_BUDGETS["max_tokens"]),
            output_schema=OutputContract(kind="text"),
            metadata={"task_id": question.task_id[:128], "suite": "gaia", "split": "course"},
        )
        started = time.monotonic()
        executed += 1
        sink = MemorySink()
        try:
            result = run_mission(request, sink, provider=provider)
            elapsed = time.monotonic() - started
            answer = str(result.output.get("answer") or "").strip()
            refs = result.output.get("evidence_refs") or []
            telemetry = _mission_telemetry(sink, result.run_id)
            row = {
                "task_id": question.task_id,
                "run_id": result.run_id,
                "submitted_answer": answer,
                "file_name": question.file_name,
                "file_error": file_error,
                "attachment_status": attachment_status,
                "attachment": attachment_meta,
                "status": result.status.value,
                "failure_class": _classify(
                    {"submitted_answer": answer, "status": result.status.value, "file_error": None}
                ),
                "error": None if result.error is None else result.error.code,
                "latency_s": round(elapsed, 3),
                "steps": result.steps_executed,
                "evidence": refs if isinstance(refs, list) else [],
                "tool_calls": telemetry["tool_calls"],
                "tool_ids": telemetry["tool_ids"],
                "authorization_denials": telemetry["authorization_denials"],
                "model_calls": telemetry["model_calls"],
                "tokens_used": telemetry["tokens_used"],
                "tokens_known": telemetry["tokens_known"],
                "recovery_classes": telemetry["recovery_classes"],
                "tool_failure_classes": telemetry["tool_failure_classes"],
                "denied_tool_ids": telemetry["denied_tool_ids"],
                "runtime_interventions": telemetry["runtime_interventions"],
                "tool_schema_tokens": telemetry["tool_schema_tokens"],
            }
        except VirtualInsanityError as exc:
            elapsed = time.monotonic() - started
            row = {
                "task_id": question.task_id,
                "run_id": None,
                "submitted_answer": "",
                "file_name": question.file_name,
                "file_error": file_error,
                "attachment_status": attachment_status,
                "attachment": attachment_meta,
                "status": "failed",
                "failure_class": "infrastructure_or_runtime",
                "error": exc.code,
                "latency_s": round(elapsed, 3),
                "steps": 0,
                "evidence": [],
                "tool_calls": 0,
                "tool_ids": [],
                "authorization_denials": 0,
                "model_calls": 0,
                "tokens_used": None,
                "tokens_known": False,
            }
            answer = ""
        if str(row.get("submitted_answer") or "").strip():
            nonempty += 1
        denial_total += int(row.get("authorization_denials") or 0)
        tool_call_total += int(row.get("tool_calls") or 0)
        if row.get("run_id"):
            if row.get("tokens_known") and row.get("tokens_used") is not None:
                token_total += int(row.get("tokens_used") or 0)
            else:
                tokens_known = False
        tasks = manifest["tasks"]
        assert isinstance(tasks, dict)
        tasks[question.task_id] = row
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        answers.append({"task_id": question.task_id, "submitted_answer": answer})
    preview = build_submission_preview(
        username=args.username or "pending-operator",
        agent_code=args.agent_code,
        answers=answers,
    )
    preview_path.write_text(json.dumps(preview.model_dump(), indent=2) + "\n", encoding="utf-8")
    preview_hash = preview_content_hash(preview, fingerprint=fingerprint)
    config_path.write_text(
        json.dumps(
            {
                "fingerprint": fingerprint,
                "preview_hash": preview_hash,
                "username": preview.username,
                "official_task_ids": [item.task_id for item in questions],
                "config": config,
                "submitted": False,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    summary = {
        "preview": str(preview_path),
        "manifest": str(manifest_path),
        "run_config": str(config_path),
        "fingerprint": fingerprint,
        "preview_hash": preview_hash,
        "submitted": False,
        "started_at": datetime.now(UTC).isoformat(),
        "ingested": ingested,
        "supported_attachments": supported_attachments,
        "executed": executed,
        "nonempty_answers": nonempty,
        "answer_coverage_is_not_accuracy": True,
        "task_count": len(answers),
        "authorization_denials": denial_total,
        "tool_calls": tool_call_total,
        "tokens_used": token_total if tokens_known else None,
        "tokens_known": tokens_known and executed > 0,
        "duration_s": round(time.monotonic() - started_monotonic, 3),
        "model_digest": identity.digest,
    }
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    json.dump(summary, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
