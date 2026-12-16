"""Run one real Mousepad mission; leave screenshot grading to the external evaluator."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evals.harness import runtime_request
from virtual_insanity.config import load_settings
from virtual_insanity.core.graph import run_mission
from virtual_insanity.models.ollama import DEFAULT_OLLAMA_URL, OllamaProvider
from virtual_insanity.observability.local_sink import MemorySink
from virtual_insanity.profiles import apply_profile_env, load_execution_profile


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--presence", action="store_true")
    args = parser.parse_args()
    profile = load_execution_profile(ROOT / "evals/profiles/visual-scene-v1.json")
    for key, value in apply_profile_env(profile).items():
        os.environ[key] = value
    os.environ["VI_VISION_MODEL"] = "qwen2.5vl:7b"
    os.environ["VI_DESKTOP_SCENE"] = "1"
    os.environ["VI_DESKTOP_GROUNDED_CLICKS"] = "1"
    os.environ["VI_VISUAL_RECORD"] = "1"
    os.environ["VI_VISUAL_DIAGNOSTICS"] = "1"
    case = {
        "id": "desktop-real-mousepad-presence" if args.presence else "desktop-real-mousepad-type",
        "suite": "desktop-real-v1",
        "split": "fresh",
        "objective": (
            "In the real Mousepad graphical editor, enter a note containing VI-REAL-24 "
            "into the blank document. Finish when the token is visibly present."
            if args.presence
            else "In the real Mousepad graphical editor, type exactly VI-REAL-17 "
            "into the blank document. Finish only after the text is visibly present."
        ),
        "enable_visual": True,
        "visual_only": True,
        "visual_apps": ["mousepad"],
        "visual_mission": "demo",
        "visual_layout_seed": 1,
        "max_steps": 12,
        "max_model_calls": 12,
        "max_tool_calls": 12,
        "timeout_seconds": 300,
    }
    provider = OllamaProvider(
        profile.model,
        base_url=DEFAULT_OLLAMA_URL,
        timeout_seconds=300,
        action_protocol=profile.protocol,
        temperature=profile.temperature,
    )
    started = time.monotonic()
    result = run_mission(
        runtime_request(case, attach_acceptance=False), MemorySink(), provider=provider
    )
    recording = load_settings().resolved_data_dir() / "visual" / result.run_id
    screenshots = sorted(recording.glob("obs-*.png"))
    report = {
        "id": case["id"],
        "run_id": result.run_id,
        "workspace_id": result.workspace_id,
        "status": result.status.value,
        "error": result.error.model_dump() if result.error else None,
        "steps": result.steps_executed,
        "latency_s": round(time.monotonic() - started, 3),
        "primary_model": profile.model,
        "primary_digest": profile.digest,
        "vision_model": "qwen2.5vl:7b",
        "recording_ref": f"visual/{result.run_id}",
        "last_screenshot_ref": f"visual/{result.run_id}/{screenshots[-1].name}"
        if screenshots
        else None,
        "evaluation_status": "awaiting_external_visual_review",
    }
    dest = ROOT / (
        "evals/results/sprint-05.1-real-mousepad-presence.json"
        if args.presence
        else "evals/results/sprint-05.1-real-mousepad.json"
    )
    dest.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
