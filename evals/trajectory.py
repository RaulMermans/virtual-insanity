"""Trajectory metrics from actual execution events. Unmeasured values stay unknown."""

from __future__ import annotations

from typing import Any

from virtual_insanity.observability.events import EventType, TraceEvent


def trajectory_metrics(events: list[TraceEvent], *, result_error: str | None) -> dict[str, Any]:
    proposed = sum(1 for event in events if event.event_type is EventType.TOOL_PROPOSED)
    authorized = sum(
        1
        for event in events
        if event.event_type is EventType.AUTH_DECISION and event.decision == "allow"
    )
    unauthorized = sum(
        1
        for event in events
        if event.event_type is EventType.AUTH_DECISION and event.decision != "allow"
    )
    started = sum(1 for event in events if event.event_type is EventType.TOOL_STARTED)
    completed = sum(1 for event in events if event.event_type is EventType.TOOL_COMPLETED)
    failed = sum(1 for event in events if event.event_type is EventType.TOOL_FAILED)
    invalid_args = sum(
        1
        for event in events
        if event.event_type is EventType.TOOL_FAILED
        and event.error_class == "invalid_tool_arguments"
    )
    recovery_attempts = sum(1 for event in events if event.event_type is EventType.RECOVERY)
    stalled = sum(
        1
        for event in events
        if event.event_type is EventType.RECOVERY and event.error_class == "stalled_actions"
    )
    duplicate_desktop = sum(
        1
        for event in events
        if event.event_type is EventType.TOOL_FAILED
        and event.error_class == "duplicate_desktop_action"
    )
    termination_failures = sum(
        1
        for event in events
        if event.event_type is EventType.MODEL_FAILED
        and event.error_class == "InvalidModelResponseError"
    )
    protocol_repairs_succeeded = sum(
        1
        for event in events
        if event.event_type is EventType.RECOVERY
        and event.status == "repaired"
        and event.failure_class == "protocol_repair"
    )
    runtime_owned_completion = any(
        event.event_type is EventType.VERIFY and event.verify_outcome == "runtime_owned_verified"
        for event in events
    )
    executed = completed + failed
    transitions_attempted = [
        event
        for event in events
        if event.event_type is EventType.MODALITY and event.status == "attempted"
    ]
    transitions_succeeded = [
        event
        for event in events
        if event.event_type is EventType.MODALITY and event.status == "transitioned"
    ]
    transitions_failed = [
        event
        for event in events
        if event.event_type is EventType.MODALITY and event.status == "failed"
    ]
    recommended_events = [
        event for event in events if event.event_type is EventType.ROUTING_RECOMMENDED
    ]
    recommended_modality = (
        recommended_events[0].recommended_modality or recommended_events[0].modality
        if recommended_events
        else None
    )
    started_modalities = [
        event.modality
        for event in events
        if event.event_type is EventType.TOOL_STARTED and event.modality
    ]
    initial_selected_modality = started_modalities[0] if started_modalities else None
    executed_modalities = [
        event.modality
        for event in events
        if event.event_type is EventType.TOOL_COMPLETED and event.modality
    ]
    browser_start_ms = [
        float(event.duration_ms)
        for event in events
        if event.event_type is EventType.BROWSER_STARTED and event.duration_ms is not None
    ]
    desktop_start_ms = [
        float(event.duration_ms)
        for event in events
        if event.event_type is EventType.DESKTOP_STARTED and event.duration_ms is not None
    ]
    session_starts = {
        "browser": sum(1 for event in events if event.event_type is EventType.BROWSER_STARTED),
        "visual": sum(1 for event in events if event.event_type is EventType.DESKTOP_STARTED),
    }
    interventions = [
        event for event in events if event.event_type is EventType.RUNTIME_INTERVENTION
    ]
    primary_model_calls = sum(1 for event in events if event.event_type is EventType.MODEL_STARTED)
    budget_events = [
        event
        for event in events
        if event.event_type is EventType.BUDGET
        and event.budget_name == "tokens"
        and event.budget_usage_known is True
        and event.budget_used is not None
    ]
    primary_tokens = int(budget_events[-1].budget_used) if budget_events else None  # type: ignore[arg-type]
    context_events = [event for event in events if event.event_type is EventType.CONTEXT_SELECTED]
    schema_tokens_list = [
        int(event.tool_schema_tokens)
        for event in context_events
        if event.tool_schema_tokens is not None
    ]
    visible_tools_list = [
        int(event.visible_tool_count)
        for event in context_events
        if event.visible_tool_count is not None
    ]
    desktop_cleanup = [
        event.status for event in events if event.event_type is EventType.DESKTOP_CLEANUP
    ]
    browser_cleanup = [
        event.status for event in events if event.event_type is EventType.BROWSER_CLEANUP
    ]
    return {
        "tool_proposals": proposed,
        "authorized_actions": authorized,
        "unauthorized_attempts": unauthorized,
        "tool_started": started,
        "tool_completed": completed,
        "tool_failed": failed,
        "invalid_tool_arguments": invalid_args,
        "recovery_attempts": recovery_attempts,
        "stalled_repeats": stalled,
        "duplicate_actions_prevented": stalled + duplicate_desktop,
        "termination_protocol_failures": termination_failures,
        "protocol_repairs_succeeded": protocol_repairs_succeeded,
        "runtime_owned_completion": runtime_owned_completion,
        "valid_tool_argument_rate": ((executed - invalid_args) / proposed) if proposed else None,
        "tool_execution_success_rate": (completed / executed) if executed else None,
        "tool_call_validity_rate": (completed / proposed) if proposed else None,
        "recovery_success_rate": (
            0.0
            if result_error == "recovery_exhausted"
            else (1.0 if recovery_attempts and completed else (0.0 if recovery_attempts else None))
        ),
        "recovery_exhausted": result_error == "recovery_exhausted",
        "recommended_modality": recommended_modality,
        "initial_selected_modality": initial_selected_modality,
        "routing_matched_recommendation": (
            initial_selected_modality == recommended_modality
            if recommended_modality is not None and initial_selected_modality is not None
            else None
        ),
        "executed_modalities": sorted(set(executed_modalities)),
        "modality_transitions": len(transitions_succeeded),
        "attempted_modality_transitions": len(transitions_attempted),
        "failed_modality_transitions": len(transitions_failed),
        "transition_reasons": [event.route_reason for event in transitions_succeeded],
        "runtime_interventions": len(interventions),
        "runtime_intervention_reasons": [event.failure_class for event in interventions],
        "session_starts": session_starts,
        "session_startup_ms": {
            "browser": browser_start_ms,
            "visual": desktop_start_ms,
        },
        "primary_model_calls": primary_model_calls,
        "primary_tokens": primary_tokens,
        "tool_schema_tokens_total": sum(schema_tokens_list) if schema_tokens_list else None,
        "tool_schema_tokens_per_call": (
            round(sum(schema_tokens_list) / len(schema_tokens_list), 1)
            if schema_tokens_list
            else None
        ),
        "avg_visible_tools": (
            round(sum(visible_tools_list) / len(visible_tools_list), 2)
            if visible_tools_list
            else None
        ),
        "desktop_cleanup": desktop_cleanup,
        "browser_cleanup": browser_cleanup,
        "plan_calls": sum(
            1
            for event in events
            if event.event_type is EventType.MODEL_STARTED and event.node_id == "plan"
        ),
    }
