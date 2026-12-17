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
    workspace: Any | None = None,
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

    if acceptance is not None:
        used_ok = {
            str(item.get("tool_id") or "") for item in observations if item.get("ok") is True
        }
        if acceptance.require_visual_interaction:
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
            last_out = desktop_ok[-1].get("output") if desktop_ok else None
            last_dict = last_out if isinstance(last_out, dict) else {}
            last_scene = last_dict.get("scene")
            dialog_open = bool(
                (isinstance(last_scene, dict) and last_scene.get("dialog"))
                or last_dict.get("in_file_dialog") is True
            )
            if not mutating_ok or dialog_open:
                reason = "dialog_still_open" if dialog_open else "missing_visual_interaction"
                evidence.append({"kind": "visual_evidence", "ok": False, "reason": reason})
                return (
                    TerminalStatus.COMPLETED,
                    VerificationStatus.INSUFFICIENT_EVIDENCE,
                    "insufficient_evidence",
                    {
                        "answer": cleaned,
                        "message": f"acceptance visual requirement failed: {reason}",
                        **output,
                    },
                    evidence,
                )
        if acceptance.require_desktop_import and "desktop_import_file" not in used_ok:
            evidence.append(
                {"kind": "desktop_import_evidence", "ok": False, "reason": "missing_desktop_import"}
            )
            return (
                TerminalStatus.COMPLETED,
                VerificationStatus.INSUFFICIENT_EVIDENCE,
                "insufficient_evidence",
                {
                    "answer": cleaned,
                    "message": "acceptance requires desktop_import_file evidence",
                    **output,
                },
                evidence,
            )
        if acceptance.require_desktop_export and "desktop_export_file" not in used_ok:
            evidence.append(
                {"kind": "desktop_export_evidence", "ok": False, "reason": "missing_desktop_export"}
            )
            return (
                TerminalStatus.COMPLETED,
                VerificationStatus.INSUFFICIENT_EVIDENCE,
                "insufficient_evidence",
                {
                    "answer": cleaned,
                    "message": "acceptance requires desktop_export_file evidence",
                    **output,
                },
                evidence,
            )
        if (
            acceptance.required_artifact_name or acceptance.required_artifact_contains
        ) and not _validate_acceptance_artifacts(
            artifacts=artifacts,
            workspace=workspace,
            acceptance=acceptance,
            required_artifact_fields=None,
        ):
            evidence.append(
                {
                    "kind": "acceptance_artifact",
                    "ok": False,
                    "reason": "acceptance_artifact_mismatch",
                }
            )
            return (
                TerminalStatus.COMPLETED,
                VerificationStatus.INSUFFICIENT_EVIDENCE,
                "insufficient_evidence",
                {
                    "answer": cleaned,
                    "message": "required acceptance artifact is missing or lacks required content",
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


@dataclass(frozen=True)
class RuntimeIntervention:
    """Structured, non-leaking discrepancy report for bounded recovery."""

    code: str
    unsatisfied_requirement: str
    supporting_observation: str
    safe_to_continue: bool
    corrective_action_category: str
    do_not_repeat: tuple[str, ...] = ()

    def to_guidance(self) -> str:
        parts = [
            f"Unsatisfied requirement ({self.code}): {self.unsatisfied_requirement}",
            f"Trusted observation: {self.supporting_observation}",
            f"Safe to continue: {'yes' if self.safe_to_continue else 'no'}",
            f"Corrective action: {self.corrective_action_category}",
        ]
        if self.do_not_repeat:
            parts.append("Do NOT repeat completed actions: " + "; ".join(self.do_not_repeat))
        return " | ".join(parts)


def _confirmed_actions_summary(observations: list[dict[str, Any]]) -> tuple[str, ...]:
    done: list[str] = []
    for item in observations:
        if item.get("ok") is not True:
            continue
        tool_id = str(item.get("tool_id") or "")
        raw_out = item.get("output")
        out: dict[str, Any] = raw_out if isinstance(raw_out, dict) else {}
        raw_args = item.get("arguments")
        args: dict[str, Any] = raw_args if isinstance(raw_args, dict) else {}
        if tool_id == "desktop_type" and out.get("action_outcome") == "confirmed":
            text = str(args.get("text") or "")[:40]
            if text:
                label = f"desktop_type({text!r})"
                if label not in done:
                    done.append(label)
        elif tool_id == "desktop_import_file":
            tname = str(out.get("target_name") or args.get("target_name") or "")
            if tname:
                label = f"desktop_import_file({tname!r})"
                if label not in done:
                    done.append(label)
        elif tool_id == "desktop_export_file":
            sname = str(out.get("source_name") or args.get("source_name") or "")
            if sname:
                label = f"desktop_export_file({sname!r})"
                if label not in done:
                    done.append(label)
        elif tool_id == "desktop_click" and out.get("clicked_label"):
            if out.get("action_outcome") in {"confirmed", "attempted"}:
                label = f"desktop_click({out['clicked_label']!r})"
                if label not in done:
                    done.append(label)
    return tuple(done[-6:])


def _validate_acceptance_artifacts(
    *,
    artifacts: list[dict[str, Any]],
    workspace: Any | None,
    acceptance: AnswerAcceptance | None,
    required_artifact_fields: list[str] | None,
) -> bool:
    from virtual_insanity.workspace import read_regular_file

    req_fields = list(required_artifact_fields or [])
    if req_fields:
        if not artifacts or workspace is None:
            return False
        matched_fields = False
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
                fld in parsed and parsed[fld] is not None for fld in req_fields
            ):
                matched_fields = True
                break
        if not matched_fields:
            return False
    if acceptance is not None and (
        acceptance.required_artifact_name or acceptance.required_artifact_contains
    ):
        if not artifacts or workspace is None:
            return False
        from pathlib import Path

        want_name = acceptance.required_artifact_name
        want_terms = list(acceptance.required_artifact_contains)
        matched_content = False
        for ref in artifacts:
            rel = ref.get("relative_path")
            if not isinstance(rel, str):
                continue
            if want_name and Path(rel).name != want_name and rel != want_name:
                continue
            target = workspace.root / rel
            if not target.is_file():
                continue
            try:
                raw = read_regular_file(target, max_bytes=workspace.limits.max_file_bytes)
                text = raw.decode("utf-8", errors="replace")
            except Exception:
                continue
            if text.strip() and all(term in text for term in want_terms):
                matched_content = True
                break
        if not matched_content:
            return False
    return True


def _candidate_answers_from_observations(observations: list[dict[str, Any]]) -> list[str]:
    """Extract grounded scalar candidates strictly from successful tool outputs."""
    candidates: list[str] = []
    seen: set[str] = set()

    def _add(val: object) -> None:
        if val is None or isinstance(val, bool):
            return
        if isinstance(val, int | float):
            text = str(int(val)) if isinstance(val, float) and val.is_integer() else str(val)
        elif isinstance(val, str):
            text = val.strip()
        else:
            return
        if text and len(text) <= 256 and text not in seen:
            seen.add(text)
            candidates.append(text)

    for item in reversed(observations):
        if item.get("ok") is not True:
            continue
        out = item.get("output")
        if isinstance(out, dict):
            for key in ("result", "sum", "value", "avg", "min", "max", "count", "answer"):
                if key in out:
                    _add(out.get(key))
            for val in _walk(out):
                if isinstance(val, str | int | float):
                    _add(val)
        elif isinstance(out, str | int | float):
            _add(out)
    return candidates


def try_runtime_owned_completion(
    *,
    observations: list[dict[str, Any]],
    artifacts: list[dict[str, Any]],
    artifacts_ok: bool | None,
    workspace: Any | None = None,
    acceptance: AnswerAcceptance | None = None,
    grader_id: str | None = None,
    required_capabilities: set[str] | None = None,
    required_artifact_fields: list[str] | None = None,
    desktop_transfer_enabled: bool = False,
    workspace_write: bool = False,
    last_error_class: str | None = None,
) -> (
    tuple[TerminalStatus, VerificationStatus, str | None, dict[str, Any], list[dict[str, Any]], str]
    | None
):
    """Authoritative runtime-owned completion when a complete trusted acceptance contract exists.

    Returns ``(status, vstatus, code, output, evidence, answer)`` ONLY when every
    mandatory precondition is independently verified. Never invents answers and
    never auto-completes open-ended missions lacking a trusted acceptance contract.
    """
    # 1. Explicit trusted acceptance contract must exist.
    has_grader = bool(grader_id and get_grader(grader_id) is not None)
    has_acceptance_rule = acceptance is not None and (
        acceptance.exact is not None or acceptance.number is not None
    )
    if not (has_grader or has_acceptance_rule):
        return None

    # 2. No outstanding approval or security requirement.
    if last_error_class in {
        "authorization_error",
        "browser_not_authorized",
        "visual_not_authorized",
        "research_not_authorized",
        "capability_unavailable",
    }:
        return None

    # 3. No unresolved action outcomes remain.
    if not observations or observations[-1].get("ok") is not True:
        return None
    if not any(item.get("ok") is True for item in observations):
        return None

    required = set(required_capabilities or ())
    if acceptance is not None and acceptance.require_visual_interaction:
        required.add("visual")

    # 4. Required interaction, modality evidence, and clean graphical state.
    if "browser" in required and not any(
        item.get("ok") is True
        and item.get("tool_id") in BROWSER_EVIDENCE_TOOLS
        and item.get("action_id") != "act-0000"
        for item in observations
    ):
        return None
    if "research" in required and not any(
        item.get("ok") is True and item.get("tool_id") in RESEARCH_EVIDENCE_TOOLS
        for item in observations
    ):
        return None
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
            return None
        last_desktop = desktop_ok[-1]
        raw_last = last_desktop.get("output")
        out: dict[str, Any] = raw_last if isinstance(raw_last, dict) else {}
        scene = out.get("scene")
        if (isinstance(scene, dict) and scene.get("dialog")) or out.get("in_file_dialog") is True:
            return None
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
            raw_item = item.get("output")
            item_out: dict[str, Any] = raw_item if isinstance(raw_item, dict) else {}
            typed_text = str((item.get("arguments") or {}).get("text") or "")
            if (
                item_out.get("action_outcome") == "uncertain"
                and item_out.get("screen_changed") is False
                and typed_text
                and typed_text not in confirmed_texts
            ):
                return None

    used_ok = {str(item.get("tool_id") or "") for item in observations if item.get("ok") is True}
    if (
        acceptance is not None
        and acceptance.require_desktop_import
        and "desktop_import_file" not in used_ok
    ):
        return None
    if (
        (acceptance is not None and acceptance.require_desktop_export)
        or (desktop_transfer_enabled and workspace_write and "visual" in required)
    ) and "desktop_export_file" not in used_ok:
        return None

    # 5. Required artifacts pass integrity AND semantic validation.
    if artifacts and artifacts_ok is not True:
        return None
    if not _validate_acceptance_artifacts(
        artifacts=artifacts,
        workspace=workspace,
        acceptance=acceptance,
        required_artifact_fields=required_artifact_fields,
    ):
        return None

    # 6. Assemble candidate answer strictly from grounded successful tool outputs.
    candidates = _candidate_answers_from_observations(observations)
    for candidate in candidates:
        status, vstatus, code, output, evidence = verify_finish(
            answer=candidate,
            unsupported=False,
            observations=observations,
            artifacts=artifacts,
            artifacts_ok=artifacts_ok,
            acceptance=acceptance,
            grader_id=grader_id,
            disposition=FinishDisposition.OBJECTIVE_COMPLETED.value,
            require_browser_evidence="browser" in required,
            require_research_evidence="research" in required,
            workspace=workspace,
        )
        if status is TerminalStatus.SUCCEEDED and vstatus is VerificationStatus.VERIFIED:
            output["completion_authority"] = "runtime_owned"
            evidence.append({"kind": "completion_authority", "ok": True, "value": "runtime_owned"})
            return status, vstatus, code, output, evidence, candidate

    return None


def evaluate_runtime_intervention(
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
) -> RuntimeIntervention | None:
    """Objective, non-leaking runtime discrepancy check before finish.

    Returns a structured ``RuntimeIntervention`` if a recoverable issue is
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
    completed = _confirmed_actions_summary(observations)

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
            return RuntimeIntervention(
                code="missing_visual_interaction",
                unsatisfied_requirement=(
                    "Visual capability is required, but no graphical interaction has succeeded yet."
                ),
                supporting_observation=(
                    f"{len(desktop_ok)} desktop observations, 0 mutating actions"
                ),
                safe_to_continue=True,
                corrective_action_category=(
                    "locate_and_execute_gui_step: locate and interact with the required GUI control"
                ),
                do_not_repeat=completed,
            )
        last_desktop = desktop_ok[-1]
        raw_out = last_desktop.get("output")
        out: dict[str, Any] = raw_out if isinstance(raw_out, dict) else {}
        obs_id = str(out.get("observation_id") or last_desktop.get("observation_id") or "latest")
        scene = out.get("scene")
        if (isinstance(scene, dict) and scene.get("dialog")) or out.get("in_file_dialog") is True:
            dlg_name = (
                (scene.get("dialog") if isinstance(scene, dict) else None)
                or out.get("window_title")
                or "file dialog"
            )
            return RuntimeIntervention(
                code="dialog_still_open",
                unsatisfied_requirement=f"A modal dialog ({dlg_name}) is still open on screen.",
                supporting_observation=(
                    f"{obs_id}: dialog={dlg_name!r}, in_file_dialog={out.get('in_file_dialog')}"
                ),
                safe_to_continue=True,
                corrective_action_category=(
                    "dismiss_or_complete_dialog: confirm Save/OK if content is ready, "
                    "or press Escape/Cancel if document content still needs to be entered"
                ),
                do_not_repeat=completed,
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
                item_obs = str(item_out.get("observation_id") or obs_id)
                return RuntimeIntervention(
                    code="unconfirmed_text_entry",
                    unsatisfied_requirement=(
                        f"Text {typed_text!r} did not appear on screen after typing "
                        "(the editable input box was not focused)."
                    ),
                    supporting_observation=(
                        f"{item_obs}: desktop_type action_outcome=uncertain, screen_changed=False"
                    ),
                    safe_to_continue=True,
                    corrective_action_category=(
                        "reobserve_and_focus_input: call desktop_locate targeting the editable "
                        "white text input box rectangle (below or beside the label, NOT the "
                        "static label text), click it, then type the text and verify it is visible"
                    ),
                    do_not_repeat=completed,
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
                return RuntimeIntervention(
                    code="editor_document_empty",
                    unsatisfied_requirement="The text editor has no typed document content yet.",
                    supporting_observation=(
                        f"{obs_id}: active_app=editor, 0 document desktop_type calls"
                    ),
                    safe_to_continue=True,
                    corrective_action_category=(
                        "enter_document_content_before_save: click the main document canvas, "
                        "type the required document content, then save"
                    ),
                    do_not_repeat=completed,
                )
        if desktop_transfer_enabled and workspace_write:
            exported = any(
                item.get("tool_id") == "desktop_export_file" and item.get("ok") is True
                for item in desktop_ok
            )
            if not exported:
                return RuntimeIntervention(
                    code="missing_desktop_export",
                    unsatisfied_requirement=(
                        "Desktop artifact export is enabled and required, but desktop_export_file "
                        "has not succeeded yet."
                    ),
                    supporting_observation=f"{obs_id}: 0 successful desktop_export_file calls",
                    safe_to_continue=True,
                    corrective_action_category=(
                        "export_saved_desktop_file: call desktop_export_file on the saved filename"
                    ),
                    do_not_repeat=completed,
                )

    # 2. Declared artifact structural & field validation
    req_fields = list(required_artifact_fields or [])
    if req_fields:
        if not artifacts:
            fields_csv = ", ".join(req_fields)
            return RuntimeIntervention(
                code="missing_required_artifact",
                unsatisfied_requirement=(
                    f"Output contract requires a written artifact with fields: {fields_csv}."
                ),
                supporting_observation="0 workspace artifacts recorded",
                safe_to_continue=True,
                corrective_action_category=(
                    "write_required_artifact: call artifact_write with complete JSON"
                ),
                do_not_repeat=completed,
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
                    fld in parsed and parsed[fld] is not None for fld in req_fields
                ):
                    matched_any = True
                    break
            if not matched_any:
                fields_csv = ", ".join(req_fields)
                return RuntimeIntervention(
                    code="incomplete_artifact_fields",
                    unsatisfied_requirement=(
                        f"Written artifact is missing required JSON fields: {fields_csv}."
                    ),
                    supporting_observation=(
                        f"{len(artifacts)} artifact(s) inspected; required fields incomplete"
                    ),
                    safe_to_continue=True,
                    corrective_action_category=(
                        "write_required_artifact: overwrite artifact with all required fields"
                    ),
                    do_not_repeat=completed,
                )

    return None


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
    """Backward-compatible wrapper returning ``(code, guidance_message)``."""
    intervention = evaluate_runtime_intervention(
        disposition=disposition,
        unsupported=unsupported,
        observations=observations,
        artifacts=artifacts,
        workspace=workspace,
        required_capabilities=required_capabilities,
        required_artifact_fields=required_artifact_fields,
        desktop_transfer_enabled=desktop_transfer_enabled,
        workspace_write=workspace_write,
    )
    if intervention is None:
        return None
    return intervention.code, intervention.to_guidance()


def dump_private_evidence(observations: list[dict[str, Any]]) -> str:
    """Full private evidence; never sent to the model by default."""

    return json.dumps(observations, default=str)
