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
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--runtime-evaluator", action="store_true")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    profile = load_execution_profile(ROOT / "evals/profiles/visual-scene-v1.json")
    for key, value in apply_profile_env(profile).items():
        os.environ[key] = value
    os.environ["VI_VISION_MODEL"] = "qwen2.5vl:7b"
    os.environ["VI_DESKTOP_SCENE"] = "1"
    os.environ["VI_DESKTOP_GROUNDED_CLICKS"] = "1"
    os.environ["VI_VISUAL_RECORD"] = "1"
    os.environ["VI_VISUAL_DIAGNOSTICS"] = "1"
    os.environ["VI_RUNTIME_EVALUATOR"] = "1" if args.runtime_evaluator else "0"
    case = {
        "id": "desktop-real-mousepad-presence" if args.presence else "desktop-real-mousepad-type",
        "suite": "desktop-real-v1",
        "split": "fresh",
        "objective": (
            "In the real Mousepad graphical editor, enter a note containing VI-REAL-24 "
            "into the blank document. Finish when the token is visibly present."
            if args.presence
            else "In the real Mousepad graphical editor, type exactly VI-REAL-17 "
            "into the blank document once. Finish as soon as VI-REAL-17 is visibly confirmed once."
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
    runs: list[dict[str, object]] = []
    for trial in range(1, max(1, args.repeats) + 1):
        started = time.monotonic()
        result = run_mission(
            runtime_request(case, attach_acceptance=False), MemorySink(), provider=provider
        )
        recording = load_settings().resolved_data_dir() / "visual" / result.run_id
        screenshots = sorted(recording.glob("obs-*.png"))
        diag_path = (
            load_settings().resolved_data_dir()
            / "workspaces"
            / (result.workspace_id or result.run_id)
            / "private"
            / "desktop"
            / "diagnostics.json"
        )
        typed_count = 0
        final_visible_text: list[str] = []
        if diag_path.is_file():
            diag = json.loads(diag_path.read_text(encoding="utf-8"))
            for obs in diag.get("observations") or []:
                if obs.get("tool_id") == "desktop_type" and obs.get("ok") is True:
                    typed_count += 1
                out = obs.get("output") if isinstance(obs.get("output"), dict) else {}
                scene = out.get("scene") if isinstance(out, dict) else None
                if isinstance(scene, dict) and isinstance(scene.get("visible_text"), list):
                    final_visible_text = [str(x) for x in scene["visible_text"]]
        token = "VI-REAL-24" if args.presence else "VI-REAL-17"
        occurrences = sum(item.count(token) for item in final_visible_text)
        runs.append(
            {
                "trial": trial,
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
                "typed_ok_calls": typed_count,
                "final_visible_text": final_visible_text,
                "token_occurrences_in_scene": occurrences,
                "exact_once_scene_ok": (occurrences == 1 and typed_count == 1)
                if not args.presence
                else (occurrences >= 1),
                "evaluation_status": "awaiting_external_visual_review",
            }
        )
    payload: object = runs[0] if args.repeats == 1 else {"runs": runs}
    dest = args.out or (
        ROOT
        / (
            "evals/results/sprint-05.1-real-mousepad-presence.json"
            if args.presence
            else "evals/results/sprint-05.1-real-mousepad.json"
        )
    )
    dest.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
