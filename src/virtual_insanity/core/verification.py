"""Deterministic objective verification. Model claims are never sufficient."""

from __future__ import annotations

import json
import re
from typing import Any

from virtual_insanity.core.contracts import TerminalStatus, VerificationStatus

_NUM = re.compile(r"-?\d+(?:\.\d+)?")


def _walk(value: object) -> list[object]:
    found: list[object] = []
    if isinstance(value, dict):
        for item in value.values():
            found.extend(_walk(item))
    elif isinstance(value, list):
        found.append(value)
        for item in value:
            found.extend(_walk(item))
    else:
        found.append(value)
    return found


def _norm_text(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip().lower())


def _numeric(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.replace(",", "").strip())
        except ValueError:
            return None
    return None


def answer_supported_by_observations(answer: str, observations: list[dict[str, Any]]) -> bool:
    """True when the answer is present as a value in successful tool outputs."""

    successful = [item for item in observations if item.get("ok") is True]
    if not successful:
        return False
    values: list[object] = []
    for item in successful:
        values.extend(_walk(item.get("output")))
    target = _norm_text(answer)
    target_num = _numeric(answer)
    texts = [_norm_text(str(item)) for item in values]
    if target in texts:
        return True
    if len(target) >= 4:
        for text in texts:
            if target in text:
                return True
    joined_lists = [
        _norm_text(", ".join(str(item) for item in value))
        for value in values
        if isinstance(value, list)
    ]
    if target in joined_lists:
        return True
    if target_num is not None:
        for value in values:
            number = _numeric(value)
            if number is not None and abs(number - target_num) < 1e-6:
                return True
    digits = [match.group(0) for match in _NUM.finditer(answer)]
    extracted = [value for value in values if isinstance(value, list)]
    for series in extracted:
        as_text = [
            str(int(item)) if isinstance(item, float) and item.is_integer() else str(item)
            for item in series
        ]
        if digits and digits == as_text:
            return True
    return False


def artifacts_exist(artifacts: list[dict[str, Any]], *, verify_file: Any | None = None) -> bool:
    if not artifacts:
        return False
    if verify_file is None:
        return True
    return bool(verify_file(artifacts))


def verify_finish(
    *,
    answer: str | None,
    unsupported: bool,
    observations: list[dict[str, Any]],
    artifacts: list[dict[str, Any]],
    artifacts_ok: bool | None,
) -> tuple[TerminalStatus, VerificationStatus, str | None, dict[str, Any], list[dict[str, Any]]]:
    """Separate execution completion, answer generation, and objective verification."""

    evidence: list[dict[str, Any]] = [
        {"kind": "execution_complete", "ok": True},
        {"kind": "answer_generated", "ok": isinstance(answer, str) and bool(answer.strip())},
    ]
    if unsupported:
        evidence.append({"kind": "unsupported_objective", "ok": True})
        return (
            TerminalStatus.REJECTED,
            VerificationStatus.UNSUPPORTED,
            "unsupported_or_unverified",
            {"message": "objective is unsupported"},
            evidence,
        )
    if not isinstance(answer, str) or not answer.strip():
        evidence.append({"kind": "objective_check", "ok": False, "reason": "missing_answer"})
        return (
            TerminalStatus.FAILED,
            VerificationStatus.INSUFFICIENT_EVIDENCE,
            "insufficient_evidence",
            {"message": "finish produced no answer"},
            evidence,
        )
    supported = answer_supported_by_observations(answer.strip(), observations)
    if artifacts:
        if artifacts_ok is not True:
            evidence.append({"kind": "artifact_check", "ok": False})
            return (
                TerminalStatus.FAILED,
                VerificationStatus.INSUFFICIENT_EVIDENCE,
                "insufficient_evidence",
                {"message": "declared artifacts do not match the workspace"},
                evidence,
            )
        evidence.append({"kind": "artifact_check", "ok": True})
        supported = True
    if supported:
        evidence.append({"kind": "objective_check", "ok": True, "method": "evidence"})
        return (
            TerminalStatus.SUCCEEDED,
            VerificationStatus.VERIFIED,
            None,
            {"answer": answer.strip()},
            evidence,
        )
    if observations:
        evidence.append({"kind": "objective_check", "ok": False, "reason": "unmatched"})
        return (
            TerminalStatus.COMPLETED,
            VerificationStatus.INSUFFICIENT_EVIDENCE,
            "insufficient_evidence",
            {
                "answer": answer.strip(),
                "message": "answer was not independently verified against tool evidence",
            },
            evidence,
        )
    evidence.append({"kind": "objective_check", "ok": False, "reason": "no_deterministic_oracle"})
    return (
        TerminalStatus.COMPLETED,
        VerificationStatus.UNVERIFIABLE,
        "unverifiable",
        {
            "answer": answer.strip(),
            "message": "objective cannot be deterministically verified",
        },
        evidence,
    )


def bounded_observations(
    observations: list[dict[str, Any]], *, max_items: int = 4, max_chars: int = 4_000
) -> list[dict[str, Any]]:
    selected = observations[-max_items:]
    blob = json.dumps(selected, default=str)
    if len(blob) <= max_chars:
        return selected
    return [
        {
            "tool_id": item.get("tool_id"),
            "ok": item.get("ok"),
            "truncated": True,
            "error_class": item.get("error_class"),
        }
        for item in selected
    ]
