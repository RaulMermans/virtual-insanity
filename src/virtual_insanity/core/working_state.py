"""Experimental per-mission working state. Opt-in; never treated as verified completion."""

from __future__ import annotations

from typing import Any


def derive_working_state(
    observations: list[dict[str, Any]],
    *,
    remaining_steps: int,
    remaining_tool_calls: int,
    current_page: dict[str, Any] | None = None,
) -> dict[str, Any]:
    completed: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    downloads: list[dict[str, Any]] = []
    for item in observations:
        tool_id = item.get("tool_id")
        if item.get("ok") is True:
            completed.append({"tool_id": tool_id, "action_id": item.get("action_id")})
            raw_output = item.get("output")
            output = raw_output if isinstance(raw_output, dict) else {}
            ref: dict[str, Any] = {"tool_id": tool_id}
            for key in ("file_id", "relative_path", "artifact_id", "sum", "count", "sha256"):
                if key in output:
                    ref[key] = output[key]
            evidence.append(ref)
            if tool_id == "browser_download":
                downloads.append(
                    {
                        "file_id": output.get("file_id"),
                        "name": output.get("name"),
                        "sha256": output.get("sha256"),
                    }
                )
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
    page = None
    if current_page:
        page = {
            "title": current_page.get("title"),
            "location": current_page.get("location"),
            "generation": current_page.get("generation"),
        }
    return {
        "completed_subgoals": completed[-8:],
        "pending_subgoals": pending,
        "evidence_refs": evidence[-8:],
        "last_errors": errors[-4:],
        "current_page": page,
        "downloaded_files": downloads[-8:],
        "remaining_steps": remaining_steps,
        "remaining_tool_calls": remaining_tool_calls,
        "note": "working state is a runtime proposal, not verified completion",
    }
