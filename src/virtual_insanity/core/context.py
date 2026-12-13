"""Bounded, evidence-preserving model context. Full run evidence stays private."""

from __future__ import annotations

import json
from typing import Any

SCALAR_KEYS = frozenset(
    {
        "value",
        "result",
        "sum",
        "avg",
        "min",
        "max",
        "count",
        "file_id",
        "artifact_id",
        "relative_path",
        "sha256",
        "size_bytes",
        "content_type",
        "row_count",
        "page_count",
        "truncated",
        "dataset",
        "key",
        "task_id",
        "kind",
        "name",
    }
)


def _clip(value: object, max_chars: int) -> tuple[object, bool]:
    if isinstance(value, str) and len(value) > max_chars:
        return value[:max_chars], True
    if isinstance(value, list) and len(value) > 8:
        return value[:8], True
    dumped = json.dumps(value, default=str)
    if len(dumped) > max_chars:
        return dumped[:max_chars], True
    return value, False


def _compact_output(output: object, *, max_chars: int) -> tuple[object, bool]:
    truncated = False
    if not isinstance(output, dict):
        clipped, cut = _clip(output, max_chars)
        return clipped, cut
    compact: dict[str, object] = {}
    for key, value in output.items():
        if key in SCALAR_KEYS or isinstance(value, int | float | bool) or value is None:
            compact[key] = value
            continue
        if key in {"rows", "files", "sample"} and isinstance(value, list):
            compact[key], cut = _clip(value, max_chars)
            truncated = truncated or cut or len(value) > 8
            continue
        if key in {"content", "text"}:
            compact[key], cut = _clip(value, min(400, max_chars))
            truncated = truncated or cut
            continue
        if key == "record" and isinstance(value, dict):
            compact[key] = value
            continue
        if key == "error_class":
            compact[key] = value
            continue
        clipped, cut = _clip(value, max_chars // 2)
        compact[key] = clipped
        truncated = truncated or cut
    if output.get("truncated") is True:
        truncated = True
        compact["truncated"] = True
    elif truncated:
        compact["truncated"] = True
    return compact, truncated


def compact_observations(
    observations: list[dict[str, Any]],
    *,
    max_items: int = 6,
    max_chars: int = 4_000,
) -> list[dict[str, Any]]:
    """Deterministic compression. Never drop scalars, file ids, or error classes."""

    selected = observations[-max_items:]
    compacted: list[dict[str, Any]] = []
    for item in selected:
        entry: dict[str, Any] = {
            "tool_id": item.get("tool_id"),
            "ok": item.get("ok"),
            "action_id": item.get("action_id"),
            "error_class": item.get("error_class"),
        }
        if item.get("error"):
            entry["error"] = item.get("error")
        arguments = item.get("arguments")
        if isinstance(arguments, dict):
            clipped_args, cut_args = _clip(arguments, min(400, max_chars // 2))
            entry["arguments"] = clipped_args
            if cut_args:
                entry["truncated"] = True
        output, cut = _compact_output(
            item.get("output"), max_chars=max_chars // max(len(selected), 1)
        )
        if item.get("ok") is True:
            entry["output"] = output
        if cut or item.get("truncated") is True:
            entry["truncated"] = True
        compacted.append(entry)
    blob = json.dumps(compacted, default=str)
    if len(blob) <= max_chars:
        return compacted
    tighter: list[dict[str, Any]] = []
    for item in compacted:
        entry = {
            "tool_id": item.get("tool_id"),
            "ok": item.get("ok"),
            "action_id": item.get("action_id"),
            "error_class": item.get("error_class"),
            "truncated": True,
        }
        output = item.get("output")
        if isinstance(output, dict):
            entry["output"] = {
                key: output[key]
                for key in SCALAR_KEYS
                if key in output and not isinstance(output[key], list | dict)
            }
            if "rows" in output and isinstance(output["rows"], list) and output["rows"]:
                entry["output"]["rows"] = output["rows"][:3]
        if item.get("error"):
            entry["error"] = item.get("error")
        arguments = item.get("arguments")
        if isinstance(arguments, dict):
            entry["arguments"] = {
                key: value for key, value in arguments.items() if not isinstance(value, list | dict)
            }
        tighter.append(entry)
    return tighter


def bounded_observations(
    observations: list[dict[str, Any]], *, max_items: int = 6, max_chars: int = 4_000
) -> list[dict[str, Any]]:
    return compact_observations(observations, max_items=max_items, max_chars=max_chars)
