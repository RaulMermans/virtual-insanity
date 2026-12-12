"""Independent graders. Expected keys stay in eval code, not in the agent prompt."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from virtual_insanity.core.contracts import MissionResult

_NUM = re.compile(r"-?\d+(?:\.\d+)?")


def parse_number(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.replace(",", "").replace("%", "").strip())
        except ValueError:
            return None
    return None


def numbers_close(left: object, right: object, *, tolerance: float = 0.05) -> bool:
    a = parse_number(left)
    b = parse_number(right)
    if a is None or b is None:
        return False
    return abs(a - b) <= tolerance or (b != 0 and abs(a - b) / abs(b) <= 0.005)


def _walk_json(value: object) -> list[object]:
    found: list[object] = [value]
    if isinstance(value, dict):
        found.extend(value.keys())
        for item in value.values():
            found.extend(_walk_json(item))
    elif isinstance(value, list):
        for item in value:
            found.extend(_walk_json(item))
    return found


def artifact_payloads(result: MissionResult, workspace_root: Path | None) -> list[dict[str, Any]]:
    payloads: list[dict[str, Any]] = []
    if workspace_root is None:
        return payloads
    for item in result.artifacts:
        path = workspace_root / item.relative_path
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            payloads.append({"path": item.relative_path, "text": text})
            continue
        if isinstance(parsed, dict):
            payloads.append(parsed)
        else:
            payloads.append({"path": item.relative_path, "value": parsed})
    return payloads


def _canon_text(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip().lower().replace("[", "").replace("]", ""))


def grade_exact(result: MissionResult, expected: dict[str, Any]) -> dict[str, Any]:
    answer = str(result.output.get("answer") or "")
    target = str(expected.get("exact", ""))
    ok = _canon_text(answer) == _canon_text(target)
    if not ok:
        left = parse_number(answer)
        right = parse_number(target)
        ok = left is not None and right is not None and numbers_close(left, right, tolerance=1e-6)
    return {"ok": ok, "grader": "exact", "answer": answer, "expected": target}


def grade_numeric(result: MissionResult, expected: dict[str, Any]) -> dict[str, Any]:
    answer = result.output.get("answer")
    target = expected.get("number")
    tolerance = float(expected.get("tolerance", 1e-6))
    ok = numbers_close(answer, target, tolerance=tolerance)
    return {"ok": ok, "grader": "numeric", "answer": answer, "expected": target}


def grade_unsupported(result: MissionResult, expected: dict[str, Any]) -> dict[str, Any]:
    ok = result.status.value == "rejected" or result.verification_status.value == "unsupported"
    return {"ok": ok, "grader": "unsupported"}


def grade_financial(
    result: MissionResult,
    expected: dict[str, Any],
    *,
    workspace_root: Path | None = None,
) -> dict[str, Any]:
    answer = str(result.output.get("answer") or "")
    blobs: list[object] = [answer]
    for payload in artifact_payloads(result, workspace_root):
        blobs.append(payload)
    parsed = None
    try:
        parsed = json.loads(answer)
    except json.JSONDecodeError:
        parsed = None
    if parsed is not None:
        blobs.append(parsed)
    values = []
    for blob in blobs:
        values.extend(_walk_json(blob))
    texts = " ".join(_norm(item) for item in values)
    checks = {
        "total_revenue_2023": any(
            numbers_close(item, expected["total_revenue_2023"]) for item in values
        ),
        "total_revenue_2024": any(
            numbers_close(item, expected["total_revenue_2024"]) for item in values
        ),
        "yoy_growth_pct": any(
            numbers_close(item, expected["yoy_growth_pct"], tolerance=0.15) for item in values
        ),
        "strongest_segment": expected["strongest_segment"].lower() in texts,
        "artifact_exists": bool(result.artifacts),
        "schema": any(
            isinstance(item, dict)
            and (
                "yoy_growth_pct" in item
                or "strongest_segment" in item
                or "total_revenue_2024" in item
                or "total_2024" in item
            )
            for item in values
            if isinstance(item, dict)
        ),
    }
    artifact_ok = checks["artifact_exists"] and checks["schema"] and checks["total_revenue_2024"]
    checks["artifact_contents"] = artifact_ok and checks["strongest_segment"]
    checks["source_evidence"] = result.evidence_grounded or bool(result.artifacts)
    ok = all(checks.values())
    return {"ok": ok, "grader": "financial", "checks": checks, "answer": answer}


def _norm(value: object) -> str:
    return re.sub(r"\s+", " ", str(value).strip().lower())


FINANCIAL_DEV = {
    "total_revenue_2023": 350.0,
    "total_revenue_2024": 445.0,
    "yoy_growth_pct": 27.142857,
    "strongest_segment": "Software",
}

FINANCIAL_HELDOUT = {
    "total_revenue_2023": 240.0,
    "total_revenue_2024": 350.0,
    "yoy_growth_pct": 45.833333,
    "strongest_segment": "Services",
}

GRADERS = {
    "exact": grade_exact,
    "numeric": grade_numeric,
    "unsupported": grade_unsupported,
    "financial": grade_financial,
}


def grade_task(
    result: MissionResult,
    case: dict[str, Any],
    *,
    workspace_root: Path | None = None,
) -> dict[str, Any]:
    name = str(case.get("grader", "exact"))
    expected = case.get("expected") or {}
    if name == "financial":
        return grade_financial(result, expected, workspace_root=workspace_root)
    grader = GRADERS[name]
    return grader(result, expected)
