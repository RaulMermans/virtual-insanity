"""Staged visual qualification: grounding, deterministic actions, LangGraph missions."""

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

from evals.graders import DESKTOP_GRADER_VERSION, GRADER_VERSION, grade_task
from evals.harness import resolve_eval_workspace, runtime_request
from virtual_insanity.core.errors import ToolError
from virtual_insanity.core.graph import run_mission
from virtual_insanity.desktop.grounding import point_in_box
from virtual_insanity.desktop.session import DesktopSession, build_image, image_present
from virtual_insanity.desktop.worker import IMAGE_NAME
from virtual_insanity.models.ollama import DEFAULT_OLLAMA_URL, OllamaProvider
from virtual_insanity.observability.local_sink import MemorySink
from virtual_insanity.profiles import apply_profile_env, load_execution_profile
from virtual_insanity.tools.vision import vision_status


def _cases(path: Path) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def _stage_a(session: DesktopSession) -> dict[str, object]:
    session.observe()
    try:
        located = session.locate("the green Confirm button")
    except ToolError as exc:
        return {
            "stage": "A",
            "ok": False,
            "reason": str(exc),
            "code": exc.code,
            "raw": session.last_grounding_text,
        }
    session.export_eval_state(session.staging_dir / "state.json")  # type: ignore[operator]
    state: dict[str, object] = {}
    state_path = session.staging_dir / "state.json" if session.staging_dir else None
    if state_path is not None and state_path.is_file():
        state = json.loads(state_path.read_text(encoding="utf-8"))
    widgets = state.get("widgets") if isinstance(state.get("widgets"), dict) else {}
    box = widgets.get("Confirm") if isinstance(widgets, dict) else None
    hit = False
    if isinstance(box, dict):
        geom = (
            int(box["x"]),
            int(box["y"]),
            int(box["x"]) + int(box["w"]),
            int(box["y"]) + int(box["h"]),
        )
        hit = point_in_box(int(located["x"]), int(located["y"]), geom, slop=12)
    return {
        "stage": "A",
        "found": located.get("found"),
        "hit": hit,
        "x": located.get("x"),
        "y": located.get("y"),
        "uncertainty": located.get("uncertainty"),
        "model_id": located.get("model_id"),
        "digest": located.get("digest"),
        "ok": hit,
    }


def _stage_b(session: DesktopSession) -> dict[str, object]:
    session.observe()
    if session.staging_dir is None:
        return {"stage": "B", "ok": False, "reason": "staging missing"}
    session.export_eval_state(session.staging_dir / "state.json")
    state_path = session.staging_dir / "state.json"
    if not state_path.is_file():
        return {"stage": "B", "ok": False, "reason": "fixture state missing"}
    state = json.loads(state_path.read_text(encoding="utf-8"))
    widgets = state.get("widgets") or {}
    confirm = widgets.get("Confirm")
    if not isinstance(confirm, dict):
        return {"stage": "B", "ok": False, "reason": "confirm bounds missing"}
    x = int(confirm["x"]) + int(confirm["w"]) // 2
    y = int(confirm["y"]) + int(confirm["h"]) // 2
    obs_id = session.current_observation_id
    session.click(x=x, y=y, observation_id=obs_id)
    session.export_eval_state(session.staging_dir / "state.json")  # type: ignore[operator]
    after = json.loads((session.staging_dir / "state.json").read_text(encoding="utf-8"))
    ok = "Confirm" in (after.get("clicked") or [])
    return {"stage": "B", "ok": ok, "clicked": after.get("clicked"), "x": x, "y": y}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--build-image", action="store_true")
    parser.add_argument("--stage", choices=("A", "B", "C", "all"), default="all")
    parser.add_argument("--task-id", action="append")
    parser.add_argument("--cases", type=Path, default=ROOT / "evals/cases/desktop.jsonl")
    parser.add_argument("--profile", type=Path, default=ROOT / "evals/profiles/visual-only.json")
    parser.add_argument("--scene", action="store_true")
    parser.add_argument("--grounded-clicks", action="store_true")
    parser.add_argument("--diagnostics", action="store_true")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    if args.scene:
        os.environ["VI_DESKTOP_SCENE"] = "1"
    if args.grounded_clicks:
        os.environ["VI_DESKTOP_GROUNDED_CLICKS"] = "1"
    if args.diagnostics:
        os.environ["VI_VISUAL_DIAGNOSTICS"] = "1"
    profile = load_execution_profile(args.profile)
    for key, value in apply_profile_env(profile).items():
        os.environ[key] = value
    os.environ.setdefault("VI_VISION_MODEL", "qwen2.5vl:7b")
    os.environ["VI_VISUAL_RECORD"] = "1"
    vision = vision_status()
    report: dict[str, object] = {
        "started_at": datetime.now(UTC).isoformat(),
        "grader_version": GRADER_VERSION,
        "desktop_grader_version": DESKTOP_GRADER_VERSION,
        "profile": profile.id,
        "image": IMAGE_NAME,
        "vision": vision,
        "stages": {},
    }
    if args.build_image or not image_present():
        build_image()
    if args.stage in {"A", "B", "all"}:
        session = DesktopSession()
        try:
            session.start(
                apps=["fixture"],
                mission="click",
                layout_seed=17,
                timeout_seconds=40.0,
            )
            if args.stage in {"A", "all"}:
                report["stages"]["A"] = _stage_a(session)  # type: ignore[index]
            if args.stage in {"B", "all"}:
                report["stages"]["B"] = _stage_b(session)  # type: ignore[index]
        finally:
            session.close()
    if args.stage in {"C", "all"}:
        provider = OllamaProvider(
            profile.model,
            base_url=DEFAULT_OLLAMA_URL,
            timeout_seconds=300.0,
            action_protocol=profile.protocol,
            temperature=profile.temperature,
        )
        identity = provider.describe()
        rows: list[dict[str, object]] = []
        cases = _cases(args.cases)
        if args.task_id:
            wanted = set(args.task_id)
            cases = [case for case in cases if case.get("id") in wanted]
        passed = 0
        for case in cases:
            request = runtime_request(case, attach_acceptance=False)
            started = time.monotonic()
            try:
                result = run_mission(request, MemorySink(), provider=provider)
            except Exception as exc:
                rows.append(
                    {
                        "id": case.get("id"),
                        "ok": False,
                        "evaluation_status": "infrastructure_error",
                        "latency_s": round(time.monotonic() - started, 3),
                        "error": {"type": type(exc).__name__, "message": str(exc)[:240]},
                    }
                )
                continue
            latency = time.monotonic() - started
            root, status = resolve_eval_workspace(result)
            grade = grade_task(result, case, workspace_root=root)
            diagnostics = {}
            vision_usage: list[dict[str, object]] = []
            if root is not None:
                private = root / "private" / "desktop"
                diagnostic_path = private / "diagnostics.json"
                usage_path = private / "vision-usage.json"
                if diagnostic_path.is_file():
                    diagnostics = json.loads(diagnostic_path.read_text(encoding="utf-8"))
                if usage_path.is_file():
                    vision_usage = json.loads(usage_path.read_text(encoding="utf-8"))
            ok = bool(grade.get("ok"))
            passed += int(ok)
            rows.append(
                {
                    "id": case.get("id"),
                    "ok": ok,
                    "evaluation_status": "graded",
                    "status": result.status.value,
                    "disposition": None
                    if result.finish_disposition is None
                    else result.finish_disposition.value,
                    "latency_s": round(latency, 3),
                    "workspace_status": status,
                    "workspace_id": result.workspace_id,
                    "run_id": result.run_id,
                    "steps": result.steps_executed,
                    "model_calls": diagnostics.get("model_calls"),
                    "tool_calls": diagnostics.get("tool_calls"),
                    "primary_tokens": diagnostics.get("tokens_used"),
                    "primary_usage_known": diagnostics.get("tokens_usage_known"),
                    "vision_calls": len(vision_usage),
                    "vision_usage": [
                        {key: value for key, value in item.items() if key != "raw_response"}
                        for item in vision_usage
                    ],
                    "grade": grade,
                    "error": None if result.error is None else result.error.model_dump(),
                    "primary_model": identity.model_id,
                    "primary_digest": identity.digest,
                }
            )
        report["stages"]["C"] = {  # type: ignore[index]
            "passed": passed,
            "total": len(cases),
            "tasks": rows,
        }
    dest = args.out or (ROOT / "evals/results/sprint-05-visual-qwen3-coder-30b.json")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2)[:4000])
    print(f"wrote {dest}")
    stage_c = report.get("stages", {}).get("C") if isinstance(report.get("stages"), dict) else None
    if isinstance(stage_c, dict) and int(stage_c.get("passed") or 0) < 6:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
