"""Trusted verification. Model claims and artifact checksums are never sufficient."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from virtual_insanity.core.contracts import (
    AnswerAcceptance,
    FinishDisposition,
    TerminalStatus,
    VerificationStatus,
)

BROWSER_EVIDENCE_TOOLS = frozenset(
    {
        "browser_navigate",
        "browser_observe",
        "browser_click",
        "browser_extract",
        "browser_back",
        "browser_download",
    }
)
RESEARCH_EVIDENCE_TOOLS = frozenset({"web_search", "web_fetch", "web_download"})

_NUM = re.compile(r"-?\d+(?:\.\d+)?")
Grader = Callable[["VerificationContext"], "GraderVerdict"]
_GRADERS: dict[str, Grader] = {}


@dataclass
class VerificationContext:
    answer: str
    observations: list[dict[str, Any]]
    artifacts: list[dict[str, Any]]
    artifact_integrity_ok: bool | None
    acceptance: AnswerAcceptance | None = None


@dataclass
class GraderVerdict:
    objective_correct: bool | None
    evidence_grounded: bool
    details: dict[str, Any] = field(default_factory=dict)


def register_grader(grader_id: str, grader: Grader) -> None:
    if not re.fullmatch(r"[a-z][a-z0-9_]{1,63}", grader_id):
        raise ValueError("invalid grader id")
    _GRADERS[grader_id] = grader


def unregister_grader(grader_id: str) -> None:
    _GRADERS.pop(grader_id, None)


def get_grader(grader_id: str) -> Grader | None:
    return _GRADERS.get(grader_id)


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


def evidence_contains_answer(answer: str, observations: list[dict[str, Any]]) -> bool:
    """Grounding helper: the answer appears in successful tool outputs.

    This never proves the output answers the user's question.
    """

    successful = [item for item in observations if item.get("ok") is True]
    if not successful:
        return False
    values: list[object] = []
    for item in successful:
        values.extend(_walk(item.get("output")))
    target = _norm_text(answer)
    target_num = _numeric(answer)
    for value in values:
        if isinstance(value, str) and _norm_text(value) == target:
            return True
        number = _numeric(value)
        if target_num is not None and number is not None and abs(number - target_num) < 1e-6:
            return True
        if isinstance(value, list):
            joined = _norm_text(", ".join(str(item) for item in value))
            if joined == target:
                return True
            as_text = [
                str(int(item)) if isinstance(item, float) and item.is_integer() else str(item)
                for item in value
            ]
            digits = [match.group(0) for match in _NUM.finditer(answer)]
            if digits and digits == as_text:
                return True
        if isinstance(value, str) and len(target) >= 4 and target in _norm_text(value):
            return True
    return False


def _acceptance_matches(answer: str, acceptance: AnswerAcceptance) -> bool:
    has_rule = False
    if acceptance.exact is not None:
        has_rule = True
        if _norm_text(answer) != _norm_text(acceptance.exact):
            left = _numeric(answer)
            right = _numeric(acceptance.exact)
            if left is None or right is None or abs(left - right) > acceptance.tolerance:
                return False
    if acceptance.number is not None:
        has_rule = True
        left = _numeric(answer)
        if left is None or abs(left - acceptance.number) > acceptance.tolerance:
            return False
    return has_rule


def _grade_acceptance(ctx: VerificationContext) -> GraderVerdict:
    if ctx.acceptance is None:
        return GraderVerdict(objective_correct=None, evidence_grounded=False)
    if not _acceptance_matches(ctx.answer, ctx.acceptance):
        return GraderVerdict(objective_correct=False, evidence_grounded=False)
    grounded = evidence_contains_answer(ctx.answer, ctx.observations)
    return GraderVerdict(objective_correct=True, evidence_grounded=grounded)


def resolve_disposition(
    *,
    disposition: str | None,
    unsupported: bool,
    answer: str | None,
) -> FinishDisposition | None:
    if unsupported:
        return FinishDisposition.CAPABILITY_UNAVAILABLE
    if isinstance(disposition, str) and disposition:
        try:
            return FinishDisposition(disposition)
        except ValueError:
            return None
    if isinstance(answer, str) and answer.strip():
        # JSON protocols may omit disposition; that is never objective_completed.
        return FinishDisposition.ANSWER_PRODUCED
    return None


def verify_finish(
    *,
    answer: str | None,
    unsupported: bool,
    observations: list[dict[str, Any]],
    artifacts: list[dict[str, Any]],
    artifacts_ok: bool | None,
    acceptance: AnswerAcceptance | None = None,
    grader_id: str | None = None,
    disposition: str | None = None,
    require_browser_evidence: bool = False,
    require_research_evidence: bool = False,
) -> tuple[TerminalStatus, VerificationStatus, str | None, dict[str, Any], list[dict[str, Any]]]:
    """Separate execution, answer, grounding, artifact integrity, and correctness."""

    resolved = resolve_disposition(disposition=disposition, unsupported=unsupported, answer=answer)
    tool_ok = any(item.get("ok") is True for item in observations)
    execution_complete = tool_ok or resolved in {
        FinishDisposition.ANSWER_PRODUCED,
        FinishDisposition.OBJECTIVE_COMPLETED,
        FinishDisposition.CAPABILITY_UNAVAILABLE,
        FinishDisposition.INSUFFICIENT_EVIDENCE,
        FinishDisposition.EXECUTION_BLOCKED,
    }
    answer_generated = isinstance(answer, str) and bool(answer.strip())
    evidence: list[dict[str, Any]] = [
        {"kind": "execution_complete", "ok": execution_complete},
        {"kind": "answer_generated", "ok": answer_generated},
        {
            "kind": "finish_disposition",
            "ok": resolved is not None,
            "value": None if resolved is None else resolved.value,
        },
        {
            "kind": "artifact_integrity",
            "ok": artifacts_ok,
            "checked": bool(artifacts),
        },
    ]
    output: dict[str, Any] = {
        "evidence_refs": [
            {
                "tool_id": item.get("tool_id"),
                "action_id": item.get("action_id"),
                "ok": item.get("ok"),
            }
            for item in observations
        ]
    }
    if resolved is not None:
        output["disposition"] = resolved.value
    if answer_generated:
        output["answer"] = answer.strip()  # type: ignore[union-attr]

    if resolved is FinishDisposition.EXECUTION_BLOCKED:
        evidence.append({"kind": "objective_correct", "ok": None})
        return (
            TerminalStatus.BLOCKED,
            VerificationStatus.UNVERIFIED,
            "capability_unavailable",
            {"message": "execution was blocked", **output},
            evidence,
        )
    if resolved is FinishDisposition.INSUFFICIENT_EVIDENCE:
        evidence.append(
            {"kind": "objective_correct", "ok": False, "reason": "insufficient_evidence"}
        )
        return (
            TerminalStatus.FAILED,
            VerificationStatus.INSUFFICIENT_EVIDENCE,
            "insufficient_evidence",
            {"message": "finish reported insufficient evidence", **output},
            evidence,
        )
    if resolved is None:
        evidence.append({"kind": "objective_correct", "ok": False, "reason": "missing_disposition"})
        return (
            TerminalStatus.FAILED,
            VerificationStatus.INSUFFICIENT_EVIDENCE,
            "insufficient_evidence",
            {"message": "finish missing disposition is not successful execution", **output},
            evidence,
        )
    if resolved is FinishDisposition.CAPABILITY_UNAVAILABLE or unsupported:
        evidence.append({"kind": "unsupported_objective", "ok": True})
        evidence.append({"kind": "objective_correct", "ok": None})
        return (
            TerminalStatus.REJECTED,
            VerificationStatus.UNSUPPORTED,
            "unsupported_or_unverified",
            {"message": "objective is unsupported", **output},
            evidence,
        )
    if (
        resolved
        in {
            FinishDisposition.ANSWER_PRODUCED,
            FinishDisposition.OBJECTIVE_COMPLETED,
        }
        and require_browser_evidence
    ):
        browser_ok = any(
            item.get("ok") is True
            and item.get("tool_id") in BROWSER_EVIDENCE_TOOLS
            and item.get("action_id") != "act-0000"
            for item in observations
        )
        evidence.append({"kind": "browser_evidence", "ok": browser_ok})
        if not browser_ok:
            evidence.append(
                {"kind": "objective_correct", "ok": False, "reason": "missing_browser_evidence"}
            )
            return (
                TerminalStatus.FAILED,
                VerificationStatus.INSUFFICIENT_EVIDENCE,
                "insufficient_evidence",
                {
                    "message": "completed browser claims require successful browser tool evidence",
                    **output,
                },
                evidence,
            )
    if (
        resolved
        in {
            FinishDisposition.ANSWER_PRODUCED,
            FinishDisposition.OBJECTIVE_COMPLETED,
        }
        and require_research_evidence
    ):
        research_ok = any(
            item.get("ok") is True and item.get("tool_id") in RESEARCH_EVIDENCE_TOOLS
            for item in observations
        )
        evidence.append({"kind": "research_evidence", "ok": research_ok})
        if not research_ok:
            evidence.append(
                {"kind": "objective_correct", "ok": False, "reason": "missing_research_evidence"}
            )
            return (
                TerminalStatus.FAILED,
                VerificationStatus.INSUFFICIENT_EVIDENCE,
                "insufficient_evidence",
                {
                    "message": "research answers require successful research tool evidence",
                    **output,
                },
                evidence,
            )
    if not answer_generated:
        evidence.append({"kind": "objective_correct", "ok": False, "reason": "missing_answer"})
        return (
            TerminalStatus.FAILED,
            VerificationStatus.INSUFFICIENT_EVIDENCE,
            "insufficient_evidence",
            {"message": "finish produced no answer", **output},
            evidence,
        )
    assert isinstance(answer, str)
    cleaned = answer.strip()
    if artifacts and artifacts_ok is not True:
        evidence.append({"kind": "objective_correct", "ok": False, "reason": "artifact_integrity"})
        return (
            TerminalStatus.FAILED,
            VerificationStatus.INSUFFICIENT_EVIDENCE,
            "insufficient_evidence",
            {
                "answer": cleaned,
                "message": "declared artifacts do not match the workspace",
                **output,
            },
            evidence,
        )

    ctx = VerificationContext(
        answer=cleaned,
        observations=observations,
        artifacts=artifacts,
        artifact_integrity_ok=artifacts_ok,
        acceptance=acceptance,
    )
    verdict: GraderVerdict
    if grader_id:
        grader = get_grader(grader_id)
        if grader is None:
            evidence.append({"kind": "objective_correct", "ok": None, "reason": "unknown_grader"})
            return (
                TerminalStatus.COMPLETED,
                VerificationStatus.UNVERIFIABLE,
                "unverifiable",
                {
                    "answer": cleaned,
                    "message": "trusted grader is not registered",
                    **output,
                },
                evidence,
            )
        verdict = grader(ctx)
    elif acceptance is not None:
        verdict = _grade_acceptance(ctx)
    else:
        # Open-ended: observations and checksums never imply objective correctness.
        evidence.append({"kind": "evidence_grounded", "ok": False, "reason": "no_oracle"})
        evidence.append(
            {"kind": "objective_correct", "ok": None, "reason": "no_deterministic_oracle"}
        )
        return (
            TerminalStatus.COMPLETED,
            VerificationStatus.UNVERIFIABLE,
            "unverifiable",
            {
                "answer": cleaned,
                "message": "objective cannot be deterministically verified",
                **output,
            },
            evidence,
        )

    evidence.append({"kind": "evidence_grounded", "ok": verdict.evidence_grounded})
    evidence.append(
        {
            "kind": "objective_correct",
            "ok": verdict.objective_correct,
            "details": verdict.details,
        }
    )
    if verdict.objective_correct is True and verdict.evidence_grounded:
        return (
            TerminalStatus.SUCCEEDED,
            VerificationStatus.VERIFIED,
            None,
            {**output, "answer": cleaned},
            evidence,
        )
    if verdict.objective_correct is False:
        return (
            TerminalStatus.COMPLETED,
            VerificationStatus.INSUFFICIENT_EVIDENCE,
            "insufficient_evidence",
            {
                "answer": cleaned,
                "message": "answer failed trusted acceptance criteria",
                **output,
            },
            evidence,
        )
    return (
        TerminalStatus.COMPLETED,
        VerificationStatus.INSUFFICIENT_EVIDENCE,
        "insufficient_evidence",
        {
            "answer": cleaned,
            "message": "answer was not independently verified against tool evidence",
            **output,
        },
        evidence,
    )


def bounded_observations(
    observations: list[dict[str, Any]], *, max_items: int = 6, max_chars: int = 4_000
) -> list[dict[str, Any]]:
    from virtual_insanity.core.context import compact_observations

    return compact_observations(observations, max_items=max_items, max_chars=max_chars)


def evaluate_runtime_finish(
    *,
    disposition: str | None,
    unsupported: bool,
    observations: list[dict[str, Any]],
    artifacts: list[dict[str, Any]],
    workspace: Any | None = None,
    required_capabilities: set[str] | None = None,
    required_artifact_fields: list[str] | None = None,
    desktop_transfer_enabled: bool = False,
    workspace_write: bool = False,
) -> tuple[str, str] | None:
    """Objective, non-leaking runtime discrepancy check before finish.

    Returns ``(discrepancy_code, guidance_message)`` if a recoverable issue is
    found, or ``None`` when no structural/state discrepancy is detected.
    Never reads hidden expected benchmark answers.
    """

    resolved = resolve_disposition(disposition=disposition, unsupported=unsupported, answer="x")
    if resolved in {
        FinishDisposition.CAPABILITY_UNAVAILABLE,
        FinishDisposition.EXECUTION_BLOCKED,
        FinishDisposition.INSUFFICIENT_EVIDENCE,
    }:
        return None
    required = required_capabilities or set()

    # 1. Required visual interaction evidence & graphical state consistency
    if "visual" in required:
        desktop_ok = [
            item
            for item in observations
            if item.get("ok") is True and str(item.get("tool_id") or "").startswith("desktop_")
        ]
        mutating_ok = [
            item
            for item in desktop_ok
            if item.get("tool_id")
            in {"desktop_click", "desktop_type", "desktop_key", "desktop_export_file"}
        ]
        if not mutating_ok:
            return (
                "missing_visual_interaction",
                "Visual capability is required, but no graphical interaction has succeeded yet. "
                "Complete the required GUI actions before finishing.",
            )
        last_desktop = desktop_ok[-1]
        raw_out = last_desktop.get("output")
        out: dict[str, Any] = raw_out if isinstance(raw_out, dict) else {}
        scene = out.get("scene")
        if (isinstance(scene, dict) and scene.get("dialog")) or out.get("in_file_dialog") is True:
            dlg_name = scene.get("dialog") if isinstance(scene, dict) else "file dialog"
            return (
                "dialog_still_open",
                f"A modal dialog ({dlg_name}) is still open on screen. "
                "Complete or dismiss the dialog before finishing.",
            )
        # Check for unconfirmed typing where screen did not change (likely unfocused input field).
        confirmed_texts = {
            str((item.get("arguments") or {}).get("text") or "")
            for item in desktop_ok
            if item.get("tool_id") == "desktop_type"
            and isinstance(item.get("output"), dict)
            and item["output"].get("action_outcome") == "confirmed"
        }
        for item in desktop_ok:
            if item.get("tool_id") != "desktop_type":
                continue
            raw_item_out = item.get("output")
            item_out: dict[str, Any] = raw_item_out if isinstance(raw_item_out, dict) else {}
            typed_text = str((item.get("arguments") or {}).get("text") or "")
            if (
                item_out.get("action_outcome") == "uncertain"
                and item_out.get("screen_changed") is False
                and typed_text
                and typed_text not in confirmed_texts
            ):
                return (
                    "unconfirmed_text_entry",
                    f"Typing {typed_text!r} did not change the screen (the input field was likely "
                    "not focused). Locate and click the input field first, type the text again, "
                    "and verify it appears on screen before finishing.",
                )
        if out.get("active_app") == "editor":
            typed_doc_ok = any(
                item.get("tool_id") == "desktop_type"
                and item.get("ok") is True
                and isinstance(item.get("output"), dict)
                and item["output"].get("typed_target_kind") != "dialog_filename"
                for item in desktop_ok
            )
            if not typed_doc_ok:
                return (
                    "editor_document_empty",
                    "The text editor has no typed document content yet. "
                    "Click the document canvas, enter the content, and save before finishing.",
                )
        if desktop_transfer_enabled and workspace_write:
            exported = any(
                item.get("tool_id") == "desktop_export_file" and item.get("ok") is True
                for item in desktop_ok
            )
            if not exported:
                return (
                    "missing_desktop_export",
                    "Desktop artifact export is enabled and required; export the saved desktop "
                    "file with desktop_export_file before finishing.",
                )

    # 2. Declared artifact structural & field validation
    req_fields = list(required_artifact_fields or [])
    if req_fields:
        if not artifacts:
            return (
                "missing_required_artifact",
                "Output contract requires a written artifact containing fields "
                f"{', '.join(req_fields)}; write it before finishing.",
            )
        if workspace is not None:
            from virtual_insanity.workspace import read_regular_file

            matched_any = False
            for ref in artifacts:
                rel = ref.get("relative_path")
                if not isinstance(rel, str):
                    continue
                target = workspace.root / rel
                if not target.is_file():
                    continue
                try:
                    raw = read_regular_file(target, max_bytes=workspace.limits.max_file_bytes)
                    parsed = json.loads(raw.decode("utf-8"))
                except Exception:
                    continue
                if isinstance(parsed, dict) and all(
                    field in parsed and parsed[field] is not None for field in req_fields
                ):
                    matched_any = True
                    break
            if not matched_any:
                return (
                    "incomplete_artifact_fields",
                    "Written artifact is missing one or more required JSON fields "
                    f"({', '.join(req_fields)}); write a complete JSON artifact before finishing.",
                )

    return None


def dump_private_evidence(observations: list[dict[str, Any]]) -> str:
    """Full private evidence; never sent to the model by default."""

    return json.dumps(observations, default=str)
