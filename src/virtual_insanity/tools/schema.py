"""Compact, resolved JSON Schema for model-facing tool contracts."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from pydantic import ValidationError


def compact_json_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Inline $ref/$defs and drop titles so the model sees real constraints."""

    defs = dict(schema.get("$defs") or schema.get("definitions") or {})

    def resolve(node: Any) -> Any:
        if isinstance(node, list):
            return [resolve(item) for item in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            name = str(node["$ref"]).rsplit("/", 1)[-1]
            merged = deepcopy(defs.get(name, {}))
            extras = {key: value for key, value in node.items() if key != "$ref"}
            merged.update(extras)
            return resolve(merged)
        out: dict[str, Any] = {}
        for key, value in node.items():
            if key in {"$defs", "definitions", "title"}:
                continue
            out[key] = resolve(value)
        return out

    keep = {key: value for key, value in schema.items() if key not in {"$defs", "definitions"}}
    compacted = resolve(keep)
    if not isinstance(compacted, dict):
        return {"type": "object"}
    return compacted


def format_validation_error(exc: ValidationError) -> str:
    """Actionable argument errors. Never rewrite the proposed arguments."""

    parts: list[str] = []
    for err in exc.errors():
        loc = ".".join(str(item) for item in err.get("loc", ()) if item != "body")
        msg = str(err.get("msg") or "invalid")
        ctx = err.get("ctx") or {}
        expected = ctx.get("expected")
        if expected is not None:
            msg = f"{msg} (expected {expected})"
        parts.append(f"{loc}: {msg}" if loc else msg)
    detail = "; ".join(parts) if parts else str(exc)
    return f"invalid tool arguments: {detail}"
