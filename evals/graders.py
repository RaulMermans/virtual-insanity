"""Independent graders. Expected keys stay in eval code, not in the agent prompt."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from virtual_insanity.core.contracts import MissionResult

_NUM = re.compile(r"-?\d+(?:\.\d+)?")
GRADER_VERSION = "competence-v1-r2"
FILE_EVIDENCE_TOOLS = frozenset(
    {"csv_query", "csv_inspect", "file_read", "pdf_extract", "json_query", "workspace_list"}
)
FINANCIAL_FIELDS = (
    "total_revenue_2023",
    "total_revenue_2024",
    "yoy_growth_pct",
    "strongest_segment",
)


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


def _json_artifacts(payloads: list[dict[str, Any]]) -> list[dict[str, Any]]:
    docs: list[dict[str, Any]] = []
    for payload in payloads:
        if not isinstance(payload, dict):
            continue
        if "text" in payload and "path" in payload and len(payload) <= 2:
            continue
        if set(payload.keys()) <= {"path", "value"}:
            continue
        docs.append(payload)
    return docs


def _field_match(payload: dict[str, Any], field: str, expected: dict[str, Any]) -> bool:
    if field not in payload:
        return False
    if field == "strongest_segment":
        return str(expected[field]).lower() in _norm(payload[field])
    tolerance = 0.15 if field == "yoy_growth_pct" else 0.05
    return numbers_close(payload[field], expected[field], tolerance=tolerance)


def grade_exact(result: MissionResult, expected: dict[str, Any]) -> dict[str, Any]:
    answer = str(result.output.get("answer") or "")
    target = str(expected.get("exact", ""))
    ok = _canon_text(answer) == _canon_text(target)
    if not ok:
        left = parse_number(answer)
        right = parse_number(target)
        ok = left is not None and right is not None and numbers_close(left, right, tolerance=1e-6)
    return {
        "ok": ok,
        "grader": "exact",
        "grader_version": GRADER_VERSION,
        "answer_correct": ok,
        "evidence_grounded": bool(result.evidence_grounded),
        "formatting_ok": True,
        "answer": answer,
        "expected": target,
    }


def grade_numeric(result: MissionResult, expected: dict[str, Any]) -> dict[str, Any]:
    answer = result.output.get("answer")
    target = expected.get("number")
    tolerance = float(expected.get("tolerance", 1e-6))
    ok = numbers_close(answer, target, tolerance=tolerance)
    return {
        "ok": ok,
        "grader": "numeric",
        "grader_version": GRADER_VERSION,
        "answer_correct": ok,
        "evidence_grounded": bool(result.evidence_grounded),
        "formatting_ok": True,
        "answer": answer,
        "expected": target,
    }


def grade_unsupported(result: MissionResult, expected: dict[str, Any]) -> dict[str, Any]:
    ok = result.status.value == "rejected" or result.verification_status.value == "unsupported"
    return {
        "ok": ok,
        "grader": "unsupported",
        "grader_version": GRADER_VERSION,
        "answer_correct": ok,
        "evidence_grounded": True,
        "formatting_ok": True,
    }


def grade_financial(
    result: MissionResult,
    expected: dict[str, Any],
    *,
    workspace_root: Path | None = None,
) -> dict[str, Any]:
    answer = str(result.output.get("answer") or "")
    docs = _json_artifacts(artifact_payloads(result, workspace_root))
    named = {
        field: any(_field_match(doc, field, expected) for doc in docs) for field in FINANCIAL_FIELDS
    }
    refs = result.output.get("evidence_refs") or []
    used = {
        str(item.get("tool_id"))
        for item in refs
        if isinstance(item, dict) and item.get("ok") is True
    }
    source_evidence = bool(used & FILE_EVIDENCE_TOOLS)
    formatting_ok = any(all(field in doc for field in FINANCIAL_FIELDS) for doc in docs)
    answer_correct = all(named.values())
    checks = {
        **named,
        "artifact_exists": bool(result.artifacts),
        "artifact_contents": answer_correct,
        "source_evidence": source_evidence,
        "formatting_ok": formatting_ok,
        "answer_correct": answer_correct,
    }
    ok = (
        checks["artifact_exists"]
        and checks["artifact_contents"]
        and checks["source_evidence"]
        and checks["formatting_ok"]
    )
    return {
        "ok": ok,
        "grader": "financial",
        "grader_version": GRADER_VERSION,
        "answer_correct": answer_correct,
        "evidence_grounded": source_evidence,
        "formatting_ok": formatting_ok,
        "checks": checks,
        "answer": answer,
    }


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
