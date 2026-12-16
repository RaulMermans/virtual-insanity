"""Live grounding qualification against evaluator-only fixture bounds."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path

from virtual_insanity.config import load_settings
from virtual_insanity.core.errors import ToolError
from virtual_insanity.desktop.grounding import point_in_box
from virtual_insanity.desktop.session import DesktopSession
from virtual_insanity.tools.vision import vision_status

ROOT = Path(__file__).resolve().parents[1]
GROUPS = (
    ("click", 17, (("Confirm", "Confirm"),)),
    ("similar", 41, (("Submit", "Submit"), ("Summit", "Summit"))),
    ("calc", 3, (("7", "7"), ("+", "+"), ("5", "5"), ("=", "="))),
    ("type", 23, (("Name text field", "Name field"), ("Accept", "Accept"))),
    ("dialog", 11, (("Continue", "Continue"), ("Finish", "Finish"))),
    ("workflow", 29, (("Title text field", "Title field"), ("Publish", "Publish"))),
)


def _known_box(widgets: dict[str, dict[str, int]], key: str) -> tuple[int, int, int, int]:
    if key.endswith(" field"):
        label = widgets[key.split()[0]]
        x, y = label["x"], label["y"] + 40
        width = 420 if key.startswith("Name") else 480
        return x, y, x + width, y + 40
    widget = widgets[key]
    return widget["x"], widget["y"], widget["x"] + widget["w"], widget["y"] + widget["h"]


def main() -> int:
    os.environ.setdefault("VI_VISION_MODEL", "qwen2.5vl:7b")
    report: dict[str, object] = {
        "started_at": datetime.now(UTC).isoformat(),
        "vision": vision_status(),
        "results": [],
    }
    rows: list[dict[str, object]] = []
    for mission, seed, targets in GROUPS:
        session = DesktopSession()
        record_dir = (
            load_settings().resolved_data_dir() / "visual" / f"grounding-{session.session_id}"
        )
        try:
            observation = session.start(
                apps=["fixture"],
                mission=mission,
                layout_seed=seed,
                timeout_seconds=300,
                record_dir=record_dir,
            )
            proposals: list[tuple[str, str, dict[str, object] | None, str | None, str | None]] = []
            for description, key in targets:
                session.last_grounding_text = None
                try:
                    located = session.locate(
                        description, observation_id=observation["observation_id"]
                    )
                    proposals.append((description, key, located, None, session.last_grounding_text))
                except ToolError as exc:
                    proposals.append(
                        (description, key, None, f"{exc.code}: {exc}", session.last_grounding_text)
                    )
            assert session.staging_dir is not None
            state_path = session.staging_dir / "state.json"
            session.export_eval_state(state_path)
            state = json.loads(state_path.read_text(encoding="utf-8"))
            widgets = state["widgets"]
            for description, key, located, error, raw_response in proposals:
                box = _known_box(widgets, key)
                hit = bool(located) and point_in_box(
                    int(located["x"]), int(located["y"]), box, slop=0
                )
                rows.append(
                    {
                        "mission": mission,
                        "target": description,
                        "observation_id": observation["observation_id"],
                        "recording": f"visual/grounding-{session.session_id}",
                        "known_box": box,
                        "located": located,
                        "hit": hit,
                        "error": error,
                        "raw_response": raw_response,
                    }
                )
        finally:
            session.close()
    report["results"] = rows
    report["hits"] = sum(bool(row["hit"]) for row in rows)
    report["total"] = len(rows)
    dest = ROOT / "evals/results/sprint-05.1-grounding-controls.json"
    dest.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"grounding {report['hits']}/{report['total']}; wrote {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
