"""Experimental per-mission working state. Opt-in; never treated as verified completion."""

from __future__ import annotations

from typing import Any

from virtual_insanity.core.plan import MissionPlan, ready_subgoal_ids, structural_subgoal_complete


def derive_working_state(
    observations: list[dict[str, Any]],
    *,
    remaining_steps: int,
    remaining_tool_calls: int,
    current_page: dict[str, Any] | None = None,
    recommended_modality: str | None = None,
    completion_reserve_active: bool = False,
    pending_finalization: list[str] | None = None,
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
            evidence_keys: tuple[str, ...] = (
                "file_id",
                "relative_path",
                "artifact_id",
                "sum",
                "count",
            )
            if not str(tool_id or "").startswith("desktop_"):
                evidence_keys = (*evidence_keys, "sha256")
            for key in evidence_keys:
                if key in output:
                    ref[key] = output[key]
            evidence.append(ref)
            if tool_id in {"browser_download", "web_download"}:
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
    searches = [
        str((item.get("arguments") or {}).get("query"))
        for item in observations
        if item.get("tool_id") == "web_search" and item.get("ok") is True
    ]
    sources = []
    for item in observations:
        payload = item.get("output")
        fetched = payload if isinstance(payload, dict) else {}
        if item.get("tool_id") in {"web_search", "web_fetch", "web_download"} and item.get("ok"):
            if item.get("tool_id") == "web_search":
                for hit in fetched.get("results") or []:
                    if isinstance(hit, dict) and hit.get("url"):
                        sources.append({"source_id": hit.get("source_id"), "url": hit.get("url")})
            elif fetched.get("url") or fetched.get("source_url"):
                sources.append(
                    {
                        "source_id": fetched.get("source_id") or fetched.get("file_id"),
                        "url": fetched.get("url") or fetched.get("source_url"),
                    }
                )
    desktop = None
    desktop_actions: list[dict[str, Any]] = []
    confirmed_typed: list[str] = []
    unconfirmed_typed: list[str] = []
    clicked_labels: list[str] = []
    imported_files: list[str] = []
    exported_files: list[str] = []
    file_saved = False
    for item in observations:
        tool_id = str(item.get("tool_id") or "")
        if tool_id.startswith("desktop_") and item.get("ok") is True:
            raw_o = item.get("output")
            if isinstance(raw_o, dict) and raw_o.get("file_saved") is True:
                file_saved = True
        if tool_id == "desktop_import_file" and item.get("ok") is True:
            raw_out = item.get("output")
            out_dict = raw_out if isinstance(raw_out, dict) else {}
            tname = str(out_dict.get("target_name") or "")
            if tname and tname not in imported_files:
                imported_files.append(tname)
        if tool_id == "desktop_export_file" and item.get("ok") is True:
            raw_out = item.get("output")
            out_dict = raw_out if isinstance(raw_out, dict) else {}
            sname = str(out_dict.get("source_name") or "")
            if sname and sname not in exported_files:
                exported_files.append(sname)
        if tool_id in {"desktop_click", "desktop_type", "desktop_key"} and item.get("ok") is True:
            raw_out = item.get("output")
            out_dict = raw_out if isinstance(raw_out, dict) else {}
            raw_args = item.get("arguments")
            args_dict: dict[str, Any] = raw_args if isinstance(raw_args, dict) else {}
            entry: dict[str, Any] = {
                "tool_id": tool_id,
                "action_outcome": out_dict.get("action_outcome"),
                "screen_changed": out_dict.get("screen_changed"),
            }
            if tool_id == "desktop_click" and out_dict.get("clicked_label"):
                lbl = str(out_dict["clicked_label"])
                entry["label"] = lbl
                if lbl not in clicked_labels:
                    clicked_labels.append(lbl)
            if tool_id == "desktop_type" and isinstance(args_dict.get("text"), str):
                typed = str(args_dict["text"])
                entry["text"] = typed[:64]
                if out_dict.get("action_outcome") == "confirmed":
                    if typed[:64] not in confirmed_typed:
                        confirmed_typed.append(typed[:64])
                    if typed[:64] in unconfirmed_typed:
                        unconfirmed_typed.remove(typed[:64])
                elif out_dict.get("action_outcome") == "uncertain" and (
                    typed[:64] not in confirmed_typed and typed[:64] not in unconfirmed_typed
                ):
                    unconfirmed_typed.append(typed[:64])
            if tool_id == "desktop_key" and args_dict.get("key"):
                entry["key"] = args_dict.get("key")
            desktop_actions.append(entry)
    snapshot_tools = {
        "desktop_observe",
        "desktop_click",
        "desktop_type",
        "desktop_key",
        "desktop_scroll",
    }
    for item in reversed(observations):
        tool_id = str(item.get("tool_id") or "")
        if tool_id in snapshot_tools and item.get("ok") is True:
            raw_desktop = item.get("output")
            desk_out = raw_desktop if isinstance(raw_desktop, dict) else {}
            scene = desk_out.get("scene") if isinstance(desk_out.get("scene"), dict) else {}
            desktop = {
                "observation_id": desk_out.get("observation_id") or item.get("observation_id"),
                "active_app": desk_out.get("active_app"),
                "window_title": desk_out.get("window_title"),
                "generation": desk_out.get("generation"),
                "dialog": scene.get("dialog") if isinstance(scene, dict) else None,
                "in_file_dialog": desk_out.get("in_file_dialog"),
                "recent_actions": desktop_actions[-4:],
                "clicked_labels": clicked_labels[-6:],
                "confirmed_typed_texts": confirmed_typed[-4:],
                "unconfirmed_typed_texts": unconfirmed_typed[-4:],
                "imported_files": imported_files[-4:],
                "exported_files": exported_files[-4:],
                "file_saved": file_saved,
            }
            if current_page is None or not current_page.get("summary"):
                desktop["summary"] = desk_out.get("summary")
            break
    pending = ["finish with the objective answer using tool evidence"]
    if any(str(item.get("tool_id") or "").startswith("desktop_") for item in observations):
        pending = [
            "verify each requested GUI step is complete in the visible scene before finishing; "
            "do not repeat already-clicked buttons or confirmed text entry; "
            "proceed to the next required step or tool once a click/type has executed"
        ]
    if searches and sources:
        pending = ["finish using retrieved sources; do not repeat the same search"]
    if not any(item.get("ok") is True for item in observations):
        pending = ["use an available tool on workspace inputs", pending[0]]
    page = None
    if current_page:
        page = {
            "title": current_page.get("title"),
            "location": current_page.get("location"),
            "generation": current_page.get("generation"),
        }
    state_out: dict[str, Any] = {
        "executed_actions": completed[-6:],
        "pending_subgoals": pending,
        "evidence_refs": evidence[-6:],
        "remaining_steps": remaining_steps,
        "remaining_tool_calls": remaining_tool_calls,
        "recommended_modality": recommended_modality,
        "note": "working state is a runtime proposal, not verified completion",
    }
    if errors:
        state_out["last_errors"] = errors[-3:]
    if page is not None:
        state_out["current_page"] = page
    if downloads:
        state_out["downloaded_files"] = downloads[-6:]
    if searches:
        state_out["search_queries"] = searches[-6:]
    if sources:
        state_out["candidate_sources"] = sources[-6:]
    if desktop is not None:
        state_out["desktop"] = desktop
    if completion_reserve_active:
        state_out["completion_reserve_active"] = True
        if pending_finalization:
            state_out["pending_finalization"] = list(pending_finalization)
    return state_out


def mission_working_state(
    observations: list[dict[str, Any]],
    *,
    remaining_steps: int,
    remaining_tool_calls: int,
    current_page: dict[str, Any] | None,
    facts: list[dict[str, Any]],
    plan: MissionPlan | None,
    active_subgoal_id: str | None,
    proposed_complete: list[str],
    verified_complete: list[str],
    artifacts: list[dict[str, Any]],
    required_artifact_fields: list[str],
    valid_refs: list[str],
) -> dict[str, Any]:
    actions = [
        {
            "tool_id": item.get("tool_id"),
            "ok": item.get("ok"),
            "action_id": item.get("action_id"),
        }
        for item in observations[-12:]
    ]
    pending: list[str] = []
    active = None
    if plan is not None:
        completed = set(verified_complete)
        pending = [item.id for item in plan.subgoals if item.id not in completed]
        if active_subgoal_id:
            match = next((item for item in plan.subgoals if item.id == active_subgoal_id), None)
            if match is not None:
                active = {
                    "id": match.id,
                    "description": match.description,
                    "expected_evidence": match.expected_evidence,
                    "completion_condition": match.completion_condition,
                    "structurally_complete": structural_subgoal_complete(
                        match, observations=observations, artifacts=artifacts
                    ),
                }
        pending_ready = ready_subgoal_ids(plan, completed)
    else:
        pending_ready = []
    refs = []
    if current_page and isinstance(current_page.get("elements"), list):
        refs = [
            str(el.get("ref"))
            for el in current_page["elements"]
            if isinstance(el, dict) and el.get("ref")
        ]
    artifact_present = bool(artifacts)
    return {
        "actions_executed": actions,
        "facts_collected": facts[-12:],
        "current_page": (
            {
                "title": current_page.get("title"),
                "location": current_page.get("location"),
                "generation": current_page.get("generation"),
            }
            if current_page
            else None
        ),
        "valid_refs": valid_refs or refs,
        "active_subgoal": active,
        "pending_subgoals": pending,
        "ready_subgoals": pending_ready,
        "proposed_subgoal_completion": list(proposed_complete),
        "verified_structural_completion": list(verified_complete),
        "required_artifacts": {
            "fields": required_artifact_fields,
            "present": artifact_present,
        },
        "remaining_execution_budget": {
            "steps": remaining_steps,
            "tool_calls": remaining_tool_calls,
            "reserve_for_artifact": bool(required_artifact_fields) and not artifact_present,
        },
        "note": (
            "structural completion is independent of model claims; "
            "all subgoals marked complete is not objective verification"
        ),
    }
