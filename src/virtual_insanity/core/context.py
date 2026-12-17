"""Bounded, evidence-preserving model context. Full run evidence stays private."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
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
        "filename",
        "url",
        "source_id",
        "snippet",
        "published",
        "query",
        "provider",
        "source_url",
        "offset",
        "untrusted",
        "duration_s",
        "engine",
        "model_id",
        "observation_id",
        "width",
        "height",
        "generation",
        "active_app",
        "uncertainty",
        "coord_space",
        "found",
        "x",
        "y",
        "summary",
        "target_ref",
        "action_outcome",
        "screen_changed",
        "clicked_label",
        "typed_chars",
        "window_title",
        "in_file_dialog",
        "file_saved",
    }
)
DESKTOP_SNAPSHOT_TOOLS = frozenset(
    {
        "desktop_observe",
        "desktop_click",
        "desktop_type",
        "desktop_key",
        "desktop_scroll",
    }
)
BROWSER_SNAPSHOT_TOOLS = frozenset(
    {
        "browser_navigate",
        "browser_observe",
        "browser_click",
        "browser_back",
    }
)
PAGE_SCALAR_KEYS = frozenset({"title", "location", "generation", "clicked"})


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
        if key in {"rows", "files", "sample", "results"} and isinstance(value, list):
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


def _element_actions(permit: object) -> list[str]:
    actions = ["extract"]
    if permit in {"nav", "control"}:
        actions.insert(0, "click")
    if permit == "download":
        actions.insert(0, "download")
    return actions


def bound_page(
    output: dict[str, Any], *, max_elements: int = 24, max_text: int = 800
) -> dict[str, Any]:
    raw_elements: list[Any] = (
        list(output.get("elements") or []) if isinstance(output.get("elements"), list) else []
    )
    elements: list[dict[str, Any]] = []
    for item in raw_elements[:max_elements]:
        if not isinstance(item, dict):
            continue
        permit = item.get("permit")
        elements.append(
            {
                "ref": item.get("ref"),
                "role": item.get("role"),
                "name": item.get("name"),
                "permit": permit,
                "href": item.get("href"),
                "actions": _element_actions(permit),
            }
        )
    text = str(output.get("text") or "")
    truncated = (
        bool(output.get("truncated")) or len(text) > max_text or len(raw_elements) > max_elements
    )
    return {
        "title": output.get("title"),
        "location": output.get("location"),
        "generation": output.get("generation"),
        "values": (
            list(output.get("values") or [])[:12] if isinstance(output.get("values"), list) else []
        ),
        "headings": list(output.get("headings") or [])[:8]
        if isinstance(output.get("headings"), list)
        else [],
        "text": text[:max_text],
        "elements": elements,
        "untrusted": True,
        "truncated": truncated,
        "clicked": output.get("clicked"),
    }


def _is_page(output: object) -> bool:
    if not isinstance(output, dict):
        return False
    return "location" in output or "elements" in output or "generation" in output


def _fact_from(item: dict[str, Any]) -> dict[str, Any] | None:
    if str(item.get("tool_id") or "").startswith("desktop_"):
        return None
    output = item.get("output")
    fact: dict[str, Any] = {
        "observation_id": item.get("observation_id"),
        "tool_id": item.get("tool_id"),
    }
    if isinstance(output, dict):
        location = output.get("location")
        if location:
            fact["source_location"] = location
        if output.get("title"):
            fact["title"] = output.get("title")
        if isinstance(output.get("values"), list) and output["values"]:
            fact["values"] = output["values"][:12]
        for key in SCALAR_KEYS:
            value = output.get(key)
            if key == "truncated":
                continue
            if value is not None and not isinstance(value, list | dict):
                fact[key] = value
    if item.get("ok") is not True and item.get("error_class"):
        fact["error_class"] = item.get("error_class")
        fact["error"] = item.get("error")
    if len(fact) <= 2:
        return None
    return fact


def _history_entry(item: dict[str, Any], *, keep_page: bool, max_chars: int) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "observation_id": item.get("observation_id"),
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
    output = item.get("output")
    if item.get("ok") is True and isinstance(output, dict):
        if str(item.get("tool_id") or "").startswith("desktop_"):
            output = {
                key: value
                for key, value in output.items()
                if key not in {"sha256", "scene", "width", "height"}
            }
        if keep_page and _is_page(output):
            page = bound_page(output)
            entry["output"] = {
                "title": page["title"],
                "location": page["location"],
                "generation": page["generation"],
                "truncated": True,
            }
        else:
            compact, cut = _compact_output(output, max_chars=max_chars)
            entry["output"] = compact
            if cut:
                entry["truncated"] = True
    elif item.get("ok") is True:
        compact, cut = _compact_output(output, max_chars=max_chars)
        entry["output"] = compact
        if cut:
            entry["truncated"] = True
    if item.get("truncated") is True:
        entry["truncated"] = True
    return entry


def _trajectory_entry(
    item: dict[str, Any], *, max_chars: int, is_latest_desktop: bool = False
) -> dict[str, Any]:
    """Validated action-result pair without live page element lists."""

    entry = _history_entry(item, keep_page=False, max_chars=max_chars)
    output = entry.get("output")
    if isinstance(output, dict):
        drop_keys = {"elements", "text"}
        if str(item.get("tool_id") or "").startswith("desktop_") and not is_latest_desktop:
            drop_keys.update({"summary", "active_app", "window_title", "coord_space"})
        cleaned = {key: value for key, value in output.items() if key not in drop_keys}
        if "title" in output or "location" in output:
            cleaned["title"] = output.get("title")
            cleaned["location"] = output.get("location")
            cleaned["generation"] = output.get("generation")
        entry["output"] = cleaned
    return entry


@dataclass
class PackedContext:
    observations: list[dict[str, Any]]
    current_page: dict[str, Any] | None = None
    facts: list[dict[str, Any]] = field(default_factory=list)
    truncated: bool = False
    trajectory: list[dict[str, Any]] = field(default_factory=list)


def pack_model_context(
    observations: list[dict[str, Any]],
    *,
    max_items: int = 6,
    max_chars: int = 4_000,
    trajectory_pairs: bool = False,
) -> PackedContext:
    """Select history under a real serialized budget. Never drop current page state."""

    numbered: list[dict[str, Any]] = []
    for index, item in enumerate(observations, start=1):
        numbered.append(
            {**item, "observation_id": item.get("observation_id") or f"obs-{index:03d}"}
        )

    current_page: dict[str, Any] | None = None
    current_id: str | None = None
    facts: list[dict[str, Any]] = []
    for item in numbered:
        fact = _fact_from(item)
        if fact is not None:
            facts.append(fact)
        output = item.get("output")
        if (
            item.get("ok") is True
            and item.get("tool_id") in DESKTOP_SNAPSHOT_TOOLS
            and isinstance(output, dict)
        ):
            raw_scene = output.get("scene")
            scene = None
            if isinstance(raw_scene, dict):
                scene = {
                    **raw_scene,
                    "visible_text": list(raw_scene.get("visible_text") or [])[:16],
                    "controls": list(raw_scene.get("controls") or [])[:12],
                    "values": list(raw_scene.get("values") or [])[:8],
                }
            current_page = {
                "title": "virtual-desktop",
                "location": output.get("observation_id"),
                "generation": output.get("generation"),
                "observation_id": output.get("observation_id"),
                "width": output.get("width"),
                "height": output.get("height"),
                "summary": output.get("summary"),
                "scene": scene,
                "active_app": output.get("active_app"),
                "untrusted": True,
            }
            current_id = str(item.get("observation_id") or output.get("observation_id"))
        if (
            item.get("ok") is True
            and item.get("tool_id") in BROWSER_SNAPSHOT_TOOLS
            and isinstance(output, dict)
            and _is_page(output)
        ):
            page = bound_page(output)
            page["observation_id"] = item.get("observation_id")
            current_page = page
            current_id = str(item.get("observation_id"))

    selected = list(numbered[-max_items:])
    if current_id and not any(str(item.get("observation_id")) == current_id for item in selected):
        current_item = next(
            item for item in numbered if str(item.get("observation_id")) == current_id
        )
        selected = [*selected[1:], current_item] if selected else [current_item]

    per_item = max_chars // max(len(selected), 1)
    history = [
        _history_entry(
            item,
            keep_page=current_id is not None and str(item.get("observation_id")) == current_id,
            max_chars=per_item,
        )
        for item in selected
    ]
    facts = facts[-12:]
    truncated = False

    def blob() -> str:
        return json.dumps(
            {"current_page": current_page, "facts": facts, "observations": history},
            default=str,
        )

    while len(blob()) > max_chars:
        truncated = True
        drop_idx = None
        for index, item in enumerate(history):
            if current_id and str(item.get("observation_id")) == current_id:
                continue
            drop_idx = index
            break
        if drop_idx is not None and not (current_page is None and len(history) <= 1):
            history.pop(drop_idx)
            continue
        if len(facts) > 4:
            facts = facts[-4:]
            continue
        scene = current_page.get("scene") if current_page else None
        if (
            current_page is not None
            and isinstance(scene, dict)
            and len(scene.get("controls") or []) > 4
        ):
            scene["controls"] = scene["controls"][:4]
            current_page["truncated"] = True
            continue
        if (
            current_page is not None
            and isinstance(scene, dict)
            and len(scene.get("visible_text") or []) > 6
        ):
            # Keep tail items so newly typed text at the end of visible_text is not dropped.
            scene["visible_text"] = scene["visible_text"][-6:]
            current_page["truncated"] = True
            continue
        if current_page and len(str(current_page.get("text") or "")) > 120:
            current_page["text"] = str(current_page.get("text") or "")[:120]
            current_page["truncated"] = True
            continue
        if current_page and len(current_page.get("elements") or []) > 8:
            current_page["elements"] = current_page["elements"][:8]
            current_page["truncated"] = True
            continue
        if current_page and len(current_page.get("headings") or []) > 2:
            current_page["headings"] = current_page["headings"][:2]
            current_page["truncated"] = True
            continue
        if current_page and current_page.get("headings"):
            current_page["headings"] = []
            current_page["truncated"] = True
            continue
        break

    if truncated and current_page is not None:
        current_page["truncated"] = True
    pair_source = numbered[-min(max_items, 4) :]
    pair_budget = min(400, max_chars // 4)
    trajectory = [
        _trajectory_entry(
            item,
            max_chars=pair_budget,
            is_latest_desktop=(
                current_id is not None and str(item.get("observation_id")) == current_id
            ),
        )
        for item in pair_source
    ]
    history_out = trajectory if trajectory_pairs else history
    return PackedContext(
        observations=history_out,
        current_page=current_page,
        facts=facts,
        truncated=truncated or len(blob()) > max_chars,
        trajectory=trajectory,
    )


def compact_observations(
    observations: list[dict[str, Any]],
    *,
    max_items: int = 6,
    max_chars: int = 4_000,
) -> list[dict[str, Any]]:
    """Deterministic compression. Never drop scalars, file ids, error classes, or current page."""

    packed = pack_model_context(observations, max_items=max_items, max_chars=max_chars)
    compacted = list(packed.observations)
    if packed.current_page is not None:
        replaced = False
        current_id = packed.current_page.get("observation_id")
        for index, item in enumerate(compacted):
            if item.get("observation_id") == current_id:
                output = dict(item.get("output") or {})
                output.update(
                    {
                        key: packed.current_page.get(key)
                        for key in (
                            "title",
                            "location",
                            "generation",
                            "values",
                            "elements",
                            "text",
                            "headings",
                            "truncated",
                            "clicked",
                        )
                        if packed.current_page.get(key) is not None
                    }
                )
                compacted[index] = {**item, "output": output, "ok": True}
                replaced = True
                break
        if not replaced:
            compacted.append(
                {
                    "tool_id": "browser_observe",
                    "ok": True,
                    "observation_id": packed.current_page.get("observation_id"),
                    "output": packed.current_page,
                    "truncated": packed.current_page.get("truncated"),
                }
            )
    return compacted


def bounded_observations(
    observations: list[dict[str, Any]], *, max_items: int = 6, max_chars: int = 4_000
) -> list[dict[str, Any]]:
    return compact_observations(observations, max_items=max_items, max_chars=max_chars)
