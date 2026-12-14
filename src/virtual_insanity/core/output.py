"""Deterministic finish serialization. Never invents facts or changes calculated values."""

from __future__ import annotations

import json
import re
from typing import Any

from virtual_insanity.core.contracts import OutputContract

_NUM = re.compile(r"-?\d+(?:\.\d+)?")
_QUOTED = re.compile(r'"([^"]+)"')


def describe_output_contract(contract: OutputContract) -> str:
    if contract.kind == "number":
        line = "finish.answer must be a single number with no extra words."
    elif contract.kind == "list":
        line = "finish.answer must be a comma-separated list with no extra words."
    elif contract.kind == "object":
        keys = ", ".join(contract.fields) or "the requested keys"
        line = f"finish.answer must be JSON containing keys: {keys}."
    elif contract.kind == "date":
        line = "finish.answer must be the requested date only."
    elif contract.kind == "name":
        line = "finish.answer must be the requested name only."
    else:
        line = "finish.answer must be only the requested text, with no extra words."
    if contract.artifact_fields:
        keys = ", ".join(contract.artifact_fields)
        line += f" Write one JSON artifact that includes keys: {keys}."
    return line


def _canonical_number(match: str) -> str:
    value = float(match)
    if value.is_integer():
        return str(int(value))
    return match


def _strip_gaia_prefix(text: str) -> str:
    stripped = text.strip()
    for prefix in ("FINAL ANSWER:", "Final Answer:", "final answer:"):
        if stripped.lower().startswith(prefix.lower()):
            return stripped[len(prefix) :].strip()
    return stripped


def apply_output_contract(answer: str, contract: OutputContract) -> tuple[str, bool, bool]:
    """Return (serialized, format_ok, corrected). At most one formatting pass."""

    text = _strip_gaia_prefix(answer.strip())
    if contract.kind == "number":
        compact = text.replace(",", "").replace("%", "").strip()
        if _NUM.fullmatch(compact):
            serialized = _canonical_number(compact)
            return serialized, True, serialized != text
        matches = _NUM.findall(text)
        if len(matches) == 1:
            return _canonical_number(matches[0]), True, True
        return text, False, False
    if contract.kind == "list":
        try:
            parsed: Any = json.loads(text)
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, list) and parsed:
            items = [
                str(int(item)) if isinstance(item, float) and item.is_integer() else str(item)
                for item in parsed
            ]
            joined = ", ".join(items)
            return joined, True, joined != text
        nums = re.findall(r"-?\d+", text)
        if nums:
            joined = ", ".join(nums)
            return joined, True, joined != text
        return text, False, False
    if contract.kind == "object":
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            return text, False, False
        try:
            parsed_obj = json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            return text, False, False
        if not isinstance(parsed_obj, dict):
            return text, False, False
        dumped = json.dumps(parsed_obj, sort_keys=True, separators=(",", ":"))
        missing = [key for key in contract.fields if key not in parsed_obj]
        return dumped, not missing, dumped != text
    quoted = _QUOTED.findall(text)
    if len(quoted) == 1 and quoted[0] != text:
        return quoted[0], True, True
    if len(text) >= 2 and text[0] == text[-1] and text[0] in {"'", '"'}:
        inner = text[1:-1]
        return inner, True, True
    return text, True, False
