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
    for item in recent:
        if item.get("ok") is False:
            raw_args = item.get("arguments")
            args = raw_args if isinstance(raw_args, dict) else {}
            ref = args.get("ref")
            if isinstance(ref, str) and ref:
                failed_controls[ref] += 1
    if failed_controls and failed_controls.most_common(1)[0][1] >= 3:
        return "no_progress"
    locations: list[str] = []
    fact_markers: list[str] = []
    for item in recent:
        if item.get("ok") is not True:
            continue
        loc = _page_location(item)
        if loc:
            locations.append(loc)
        raw_output = item.get("output")
        output = raw_output if isinstance(raw_output, dict) else {}
        for key in ("file_id", "artifact_id", "sha256", "sum", "count", "observation_id"):
            if output.get(key) is not None:
                fact_markers.append(f"{key}:{output.get(key)}")
        if item.get("tool_id") == "desktop_click":
            fact_markers.append(f"shot:{output.get('sha256')}")
        values = output.get("values")
        if isinstance(values, list) and values:
            fact_markers.append(f"values:{values[:4]}")
    unique_pages = set(locations)
    if len(locations) >= 4 and len(unique_pages) <= 2 and len(set(fact_markers)) <= 1:
        return "no_progress"
    return None
