"""Generic progress signals. No fixture routes or expected answers."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from typing import Any

MAX_REPLANS = 2


def action_fingerprint(tool_id: str, arguments: dict[str, Any]) -> str:
    blob = json.dumps({"tool_id": tool_id, "arguments": arguments}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _page_location(item: dict[str, Any]) -> str | None:
    output = item.get("output")
    if not isinstance(output, dict):
        return None
    location = output.get("location")
    return str(location) if location else None


def detect_no_progress(
    observations: list[dict[str, Any]],
    *,
    artifacts: list[dict[str, Any]],
    required_artifact: bool,
    last_error_class: str | None = None,
) -> str | None:
    """Return a generic stall class, or None when progress is plausible."""

    del artifacts, required_artifact, last_error_class
    if not observations:
        return None
    recent = observations[-8:]
    failed_controls: Counter[str] = Counter()
    failed_desktop_targets: Counter[str] = Counter()
    for item in recent:
        if item.get("ok") is False:
            raw_args = item.get("arguments")
            args = raw_args if isinstance(raw_args, dict) else {}
            ref = args.get("ref")
            if isinstance(ref, str) and ref:
                failed_controls[ref] += 1
            if item.get("tool_id") == "desktop_locate":
                description = args.get("description")
                if isinstance(description, str) and description:
                    failed_desktop_targets[description.casefold().strip()] += 1
    if failed_controls and failed_controls.most_common(1)[0][1] >= 3:
        return "no_progress"
    if failed_desktop_targets and failed_desktop_targets.most_common(1)[0][1] >= 2:
        return "no_progress"
    locations: list[str] = []
    fact_markers: list[str] = []
    desktop_scenes: list[str] = []
    for item in recent:
        if item.get("ok") is not True:
            continue
        loc = _page_location(item)
        if loc:
            locations.append(loc)
        raw_output = item.get("output")
        output = raw_output if isinstance(raw_output, dict) else {}
        is_desktop = str(item.get("tool_id") or "").startswith("desktop_")
        for key in ("file_id", "artifact_id", "sum", "count"):
            if output.get(key) is not None:
                fact_markers.append(f"{key}:{output.get(key)}")
        if not is_desktop:
            for key in ("sha256", "observation_id"):
                if output.get(key) is not None:
                    fact_markers.append(f"{key}:{output.get(key)}")
        scene = output.get("scene")
        mutating_desktop = str(item.get("tool_id") or "") in {
            "desktop_click",
            "desktop_type",
            "desktop_key",
            "desktop_scroll",
        }
        if mutating_desktop and isinstance(scene, dict):
            semantic = {key: value for key, value in scene.items() if key != "observation_id"}
            desktop_scenes.append(json.dumps(semantic, sort_keys=True, default=str))
        values = output.get("values")
        if isinstance(values, list) and values:
            fact_markers.append(f"values:{values[:4]}")
    unique_pages = set(locations)
    if len(desktop_scenes) >= 4 and len(set(desktop_scenes[-4:])) == 1:
        return "no_progress"
    if len(locations) >= 4 and len(unique_pages) <= 2 and len(set(fact_markers)) <= 1:
        return "no_progress"
    return None
