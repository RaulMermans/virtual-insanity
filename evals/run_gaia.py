"""Official course GAIA runner. Does not submit unless --submit is passed."""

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
from virtual_insanity.core.errors import VirtualInsanityError
from virtual_insanity.core.graph import run_mission
from virtual_insanity.gaia.client import (
    build_submission_preview,
    download_task_file,
    fetch_questions,
    submit_answers,
)
from virtual_insanity.models.ollama import DEFAULT_OLLAMA_URL, PROMPT_VERSION, OllamaProvider
from virtual_insanity.observability.local_sink import MemorySink
from virtual_insanity.profiles import QUALIFIED_DIGEST, apply_profile_env, load_execution_profile
from virtual_insanity.workspace import ALLOWED_SUFFIXES

GAIA_BLOCKLIST = (
    "gaia-benchmark",
    "huggingface.co/datasets/gaia-benchmark",
    "answers.json",
    "ground truth",
)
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


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--profile", type=Path, default=ROOT / "evals/profiles/qualified-react.json"
    )
    parser.add_argument("--username", default="")
    parser.add_argument(
        "--agent-code",
        default="https://huggingface.co/spaces/RaulMermans/virtual-insanity/tree/main",
    )
    parser.add_argument("--submit", action="store_true", help="Operator-approved POST /submit")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--task-id", action="append")
    args = parser.parse_args()
    profile = load_execution_profile(args.profile)
    for key, value in apply_profile_env(profile).items():
        os.environ[key] = value
    from virtual_insanity.config import load_settings

    settings = load_settings()
    manifest_path = settings.resolved_data_dir() / "gaia" / "manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    else:
        manifest = {
            "profile": profile.model_dump(),
            "prompt_version": PROMPT_VERSION,
            "tasks": {},
        }
    questions = fetch_questions()
    if args.task_id:
        wanted = set(args.task_id)
        questions = [item for item in questions if item.task_id in wanted]
    if args.limit:
        questions = questions[: args.limit]
    provider = OllamaProvider(
        profile.model,
        base_url=DEFAULT_OLLAMA_URL,
        timeout_seconds=240.0,
        action_protocol=profile.protocol,
        temperature=profile.temperature,
    )
    identity = provider.describe()
    manifest["model_digest"] = identity.digest
    manifest["digest_matches_qualified"] = identity.digest == QUALIFIED_DIGEST
    answers: list[dict[str, str]] = []
    for question in questions:
        existing = manifest["tasks"].get(question.task_id)
        if isinstance(existing, dict) and existing.get("submitted_answer"):
            answers.append(
                {"task_id": question.task_id, "submitted_answer": str(existing["submitted_answer"])}
            )
            continue
        inputs: list[str] = []
        file_error = None
        if question.file_name:
            try:
                blob = download_task_file(question.task_id)
                staged = _stage_file(
                    question.task_id,
                    question.file_name,
                    blob,
                    settings.resolved_data_dir(),
                )
                if Path(staged).suffix.lower() not in ALLOWED_SUFFIXES:
                    file_error = "unsupported_attachment"
                else:
                    inputs = [staged]
            except Exception as exc:
                file_error = type(exc).__name__
        objective = (
            "Answer the following question using authorized research tools and workspace files. "
            "Return only the exact answer with no prefix. "
            f"Question: {question.question}"
        )
        if any(token in objective.lower() for token in GAIA_BLOCKLIST):
            objective = question.question
        request = MissionRequest(
            objective=objective,
            dry_run=False,
            enable_research=True,
            input_paths=inputs,
            max_steps=16,
            max_model_calls=16,
            max_tool_calls=16,
            timeout_seconds=240.0,
            max_tokens=100_000,
            output_schema=OutputContract(kind="text"),
            metadata={"task_id": question.task_id[:128], "suite": "gaia", "split": "course"},
        )
        started = time.monotonic()
        try:
            result = run_mission(request, MemorySink(), provider=provider)
            elapsed = time.monotonic() - started
            answer = str(result.output.get("answer") or "").strip()
            row = {
                "task_id": question.task_id,
                "run_id": result.run_id,
                "submitted_answer": answer,
                "file_name": question.file_name,
                "file_error": file_error,
                "status": result.status.value,
                "error": None if result.error is None else result.error.code,
                "latency_s": round(elapsed, 3),
                "steps": result.steps_executed,
            }
        except VirtualInsanityError as exc:
            elapsed = time.monotonic() - started
            row = {
                "task_id": question.task_id,
                "run_id": None,
                "submitted_answer": "",
                "file_name": question.file_name,
                "file_error": file_error,
                "status": "failed",
                "error": exc.code,
                "latency_s": round(elapsed, 3),
                "steps": 0,
            }
            answer = ""
        manifest["tasks"][question.task_id] = row
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        answers.append({"task_id": question.task_id, "submitted_answer": answer})
    preview = build_submission_preview(
        username=args.username or "pending-operator",
        agent_code=args.agent_code,
        answers=answers,
    )
    preview_path = manifest_path.with_name("submission-preview.json")
    preview_path.write_text(json.dumps(preview.model_dump(), indent=2) + "\n", encoding="utf-8")
    payload: dict[str, object] = {
        "preview": str(preview_path),
        "manifest": str(manifest_path),
        "submitted": False,
        "started_at": datetime.now(UTC).isoformat(),
        "task_count": len(answers),
    }
    if args.submit:
        payload["score_response"] = submit_answers(preview, approved=True)
        payload["submitted"] = True
    json.dump(payload, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
