"""Compact live qualification for Sprint 4.1 attachments and research."""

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
from virtual_insanity.core.graph import run_mission
from virtual_insanity.models.ollama import DEFAULT_OLLAMA_URL, PROMPT_VERSION, OllamaProvider
from virtual_insanity.observability.local_sink import MemorySink
from virtual_insanity.profiles import QUALIFIED_DIGEST, apply_profile_env, load_execution_profile
from virtual_insanity.tools.audio import audio_status
from virtual_insanity.tools.vision import vision_status

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000a49444154789c63000100000500010d0a2db40000000049454e44ae426082"
)


def _write_fixtures(dest: Path) -> dict[str, str]:
    dest.mkdir(parents=True, exist_ok=True)
    xlsx = dest / "sales.xlsx"
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "sales"
    sheet["A1"] = "region"
    sheet["B1"] = "qty"
    sheet["A2"] = "north"
    sheet["B2"] = 4
    sheet["A3"] = "south"
    sheet["B3"] = 6
    book.save(xlsx)
    py_path = dest / "mod.py"
    py_path.write_text("VALUE = 42\n\ndef answer() -> int:\n    return VALUE\n", encoding="utf-8")
    png_path = dest / "dot.png"
    png_path.write_bytes(PNG)
    mp3_path = dest / "clip.mp3"
    mp3_path.write_bytes(b"ID3" + b"\x00" * 32 + b"\xff\xfb" + b"\x00" * 64)
    return {
        "xlsx": str(xlsx),
        "py": str(py_path),
        "png": str(png_path),
        "mp3": str(mp3_path),
    }


def _cases(paths: dict[str, str]) -> list[dict[str, object]]:
    vision = vision_status()
    audio = audio_status()
    cases: list[dict[str, object]] = [
        {
            "id": "mm-web-gold",
            "suite": "multimodal",
            "enable_research": True,
            "grader": "exact",
            "expected": {"exact": "Au"},
            "max_steps": 10,
            "timeout_seconds": 180,
            "max_model_calls": 10,
            "max_tool_calls": 10,
            "output_schema": {"kind": "text"},
            "objective": (
                "Using public Wikipedia via search and page retrieval, what is the "
                "chemical symbol for gold? Return only the symbol."
            ),
        },
        {
            "id": "mm-multi-source",
            "suite": "multimodal",
            "enable_research": True,
            "grader": "exact",
            "expected": {"exact": "Guido van Rossum"},
            "max_steps": 12,
            "timeout_seconds": 180,
            "max_model_calls": 12,
            "max_tool_calls": 12,
            "output_schema": {"kind": "text"},
            "objective": (
                "Search Wikipedia for the Python programming language, retrieve the article, "
                "and return only the full name of its original creator/designer."
            ),
        },
        {
            "id": "mm-excel-sum",
            "suite": "multimodal",
            "grader": "exact",
            "expected": {"exact": "10"},
            "input_paths": [paths["xlsx"]],
            "max_steps": 8,
            "timeout_seconds": 180,
            "output_schema": {"kind": "number"},
            "objective": (
                "The workspace contains sales.xlsx. Sum the qty column. Return only the integer."
            ),
        },
        {
            "id": "mm-python-const",
            "suite": "multimodal",
            "grader": "exact",
            "expected": {"exact": "42"},
            "input_paths": [paths["py"]],
            "max_steps": 6,
            "timeout_seconds": 120,
            "output_schema": {"kind": "number"},
            "objective": (
                "Inspect the workspace Python source without executing it. "
                "What integer does answer() return? Return only the integer."
            ),
        },
        {
            "id": "mm-image",
            "suite": "multimodal",
            "grader": "unsupported" if not vision.get("ready") else "contains",
            "expected": {} if not vision.get("ready") else {"contains": ["png", "pixel", "image"]},
            "input_paths": [paths["png"]],
            "max_steps": 6,
            "timeout_seconds": 180,
            "objective": (
                "A PNG is in the workspace. If a local vision model is available, describe "
                "the image in one short sentence. If vision is unavailable, finish with "
                "capability_unavailable. Do not invent pixel content."
            ),
        },
        {
            "id": "mm-audio",
            "suite": "multimodal",
            "grader": "unsupported" if not audio.get("ready") else "contains",
            "expected": {},
            "input_paths": [paths["mp3"]],
            "max_steps": 6,
            "timeout_seconds": 180,
            "objective": (
                "An MP3 is in the workspace. If local transcription is available, transcribe it. "
                "If unavailable, finish with capability_unavailable. Do not invent lyrics."
            ),
        },
    ]
    return cases


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--profile", type=Path, default=ROOT / "evals/profiles/qualified-react.json"
    )
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    profile = load_execution_profile(args.profile)
    for key, value in apply_profile_env(profile).items():
        os.environ[key] = value
    fixtures = _write_fixtures(ROOT / "evals" / "fixtures" / "multimodal")
    cases = _cases(fixtures)
    provider = OllamaProvider(
        profile.model,
        base_url=DEFAULT_OLLAMA_URL,
        timeout_seconds=180.0,
        action_protocol=profile.protocol,
        temperature=profile.temperature,
    )
    identity = provider.describe()
    report: dict[str, object] = {
        "suite": "multimodal-qual",
        "started_at": datetime.now(UTC).isoformat(),
        "profile": profile.model_dump(),
        "prompt_version": PROMPT_VERSION,
        "grader_version": GRADER_VERSION,
        "model_digest": identity.digest,
        "digest_matches_qualified": identity.digest == QUALIFIED_DIGEST,
        "vision": vision_status(),
        "audio": audio_status(),
        "search": __import__(
            "virtual_insanity.research.gateway", fromlist=["search_provider_status"]
        ).search_provider_status(),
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
                    "grade": grade,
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
        ROOT
        / "evals"
        / "results"
        / f"sprint-04.1-multimodal-{profile.model.replace(':', '-')}.json"
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    json.dump({"passed": passed, "total": len(cases), "out": str(target)}, sys.stdout)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
