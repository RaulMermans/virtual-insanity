"""Experimental per-mission working state. Opt-in; never treated as verified completion."""

from __future__ import annotations

from typing import Any


def derive_working_state(
    observations: list[dict[str, Any]],
    *,
    remaining_steps: int,
    remaining_tool_calls: int,
) -> dict[str, Any]:
    completed: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    for item in observations:
        tool_id = item.get("tool_id")
        if item.get("ok") is True:
            completed.append({"tool_id": tool_id, "action_id": item.get("action_id")})
            raw_output = item.get("output")
            output = raw_output if isinstance(raw_output, dict) else {}
            ref: dict[str, Any] = {"tool_id": tool_id}
            for key in ("file_id", "relative_path", "artifact_id", "sum", "count"):
                if key in output:
                    ref[key] = output[key]
            evidence.append(ref)
        else:
            errors.append(
                {
                    "tool_id": tool_id,
                    "error_class": item.get("error_class"),
                    "error": item.get("error"),
                }
            )
    pending = ["finish with the objective answer using tool evidence"]
    if not any(item.get("ok") is True for item in observations):
        pending = ["use an available tool on workspace inputs", pending[0]]
    return {
        "completed_subgoals": completed[-8:],
        "pending_subgoals": pending,
        "evidence_refs": evidence[-8:],
        "last_errors": errors[-4:],
        "remaining_steps": remaining_steps,
        "remaining_tool_calls": remaining_tool_calls,
        "note": "working state is a runtime proposal, not verified completion",
    }
