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


def _png_text(path: Path, text: str) -> None:
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (320, 80), "white")
    ImageDraw.Draw(image).text((16, 24), text, fill="black")
    image.save(path, "PNG")


def _png_spatial(path: Path) -> None:
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (200, 80), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((10, 20, 70, 60), fill="red")
    draw.rectangle((130, 20, 190, 60), fill="blue")
    image.save(path, "PNG")


def _png_shape(path: Path) -> None:
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (120, 120), "white")
    ImageDraw.Draw(image).ellipse((20, 20, 100, 100), fill="green")
    image.save(path, "PNG")


def _speech_mp3(path: Path) -> bool:
    import shutil
    import subprocess
    import tempfile
    import urllib.request

    if path.is_file() and path.stat().st_size > 256:
        return True
    ffmpeg = shutil.which("ffmpeg") or str(Path.home() / ".local/bin/ffmpeg")
    if not Path(ffmpeg).is_file():
        return False
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "jfk.flac"
        try:
            urllib.request.urlretrieve(
                "https://github.com/openai/whisper/raw/main/tests/jfk.flac",
                src,
            )
        except OSError:
            return False
        if not src.is_file() or src.stat().st_size < 1000:
            return False
        encoded = subprocess.run(
            [ffmpeg, "-y", "-i", str(src), "-codec:a", "libmp3lame", "-q:a", "7", str(path)],
            check=False,
            capture_output=True,
        )
        return encoded.returncode == 0 and path.is_file() and path.stat().st_size > 256


def _write_fixtures(dest: Path, *, qty_values: tuple[int, int]) -> dict[str, str]:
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
    sheet["B2"] = qty_values[0]
    sheet["A3"] = "south"
    sheet["B3"] = qty_values[1]
    book.save(xlsx)
    py_path = dest / "mod.py"
    py_path.write_text("VALUE = 42\n\ndef answer() -> int:\n    return VALUE\n", encoding="utf-8")
    text_png = dest / "label.png"
    spatial_png = dest / "sides.png"
    shape_png = dest / "circle.png"
    _png_text(text_png, "VI-42")
    _png_spatial(spatial_png)
    _png_shape(shape_png)
    mp3_path = dest / "speech.mp3"
    speech = _speech_mp3(mp3_path)
    return {
        "xlsx": str(xlsx),
        "py": str(py_path),
        "png_text": str(text_png),
        "png_spatial": str(spatial_png),
        "png_shape": str(shape_png),
        "mp3": str(mp3_path) if speech else "",
    }


def _cases(paths: dict[str, str], *, qty_sum: int) -> list[dict[str, object]]:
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
            "expected": {"exact": str(qty_sum)},
            "input_paths": [paths["xlsx"]],
            "max_steps": 8,
            "timeout_seconds": 180,
            "output_schema": {"kind": "number"},
            "objective": (
                "The workspace contains sales.xlsx. Use excel_query with aggregate fn sum on "
                "qty. Return only the integer from the tool result."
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
            "id": "mm-image-text",
            "suite": "multimodal",
            "grader": "unsupported" if not vision.get("ready") else "exact",
            "expected": {} if not vision.get("ready") else {"exact": "VI-42"},
            "input_paths": [paths["png_text"]],
            "max_steps": 6,
            "timeout_seconds": 180,
            "objective": (
                "A PNG is in the workspace. If local vision is available, use image_ask to read "
                "the exact printed token and return only that token. If vision is unavailable, "
                "finish with capability_unavailable. Do not guess."
            ),
        },
        {
            "id": "mm-image-spatial",
            "suite": "multimodal",
            "grader": "unsupported" if not vision.get("ready") else "exact",
            "expected": {} if not vision.get("ready") else {"exact": "left"},
            "input_paths": [paths["png_spatial"]],
            "max_steps": 6,
            "timeout_seconds": 180,
            "objective": (
                "A PNG shows a red rectangle and a blue rectangle. If local vision is available, "
                "use image_ask and return only 'left' or 'right' for the red rectangle's side. "
                "If vision is unavailable, finish with capability_unavailable."
            ),
        },
        {
            "id": "mm-image-shape",
            "suite": "multimodal",
            "grader": "unsupported" if not vision.get("ready") else "exact",
            "expected": {} if not vision.get("ready") else {"exact": "circle"},
            "input_paths": [paths["png_shape"]],
            "max_steps": 6,
            "timeout_seconds": 180,
            "objective": (
                "A PNG contains one filled shape. If local vision is available, use image_ask "
                "and return only 'circle' or 'square'. If vision is unavailable, finish with "
                "capability_unavailable."
            ),
        },
        {
            "id": "mm-audio",
            "suite": "multimodal",
            "grader": "unsupported" if not audio.get("ready") or not paths["mp3"] else "contains",
            "expected": (
                {}
                if not audio.get("ready") or not paths["mp3"]
                else {"contains": ["ask not", "your country", "can do for you"]}
            ),
            "input_paths": [paths["mp3"]] if paths["mp3"] else [],
            "max_steps": 6,
            "timeout_seconds": 180,
            "objective": (
                "If an MP3 is in the workspace and local transcription is available, transcribe "
                "it with audio_transcribe and return the transcript. If unavailable, finish with "
                "capability_unavailable. Do not invent speech."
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
    qty_values = (3, 11)
    fixtures = _write_fixtures(ROOT / "evals" / "fixtures" / "multimodal", qty_values=qty_values)
    cases = _cases(fixtures, qty_sum=sum(qty_values))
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
                    "tools_used": [
                        item.get("tool_id")
                        for item in (result.output.get("evidence_refs") or [])
                        if isinstance(item, dict)
                    ],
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
        / f"sprint-04.2-multimodal-{profile.model.replace(':', '-')}.json"
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    json.dump({"passed": passed, "total": len(cases), "out": str(target)}, sys.stdout)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
