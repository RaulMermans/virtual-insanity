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
    executed = completed + failed
    transitions = [event for event in events if event.event_type is EventType.MODALITY]
    executed_modalities = [
        event.modality
        for event in events
        if event.event_type is EventType.TOOL_COMPLETED and event.modality
    ]
    session_starts = {
        "browser": sum(1 for event in events if event.event_type is EventType.BROWSER_STARTED),
        "visual": sum(1 for event in events if event.event_type is EventType.DESKTOP_STARTED),
    }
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
        "valid_tool_argument_rate": ((executed - invalid_args) / proposed) if proposed else None,
        "tool_execution_success_rate": (completed / executed) if executed else None,
        "tool_call_validity_rate": (completed / proposed) if proposed else None,
        "recovery_success_rate": (
            0.0
            if result_error == "recovery_exhausted"
            else (1.0 if recovery_attempts and completed else (0.0 if recovery_attempts else None))
        ),
        "recovery_exhausted": result_error == "recovery_exhausted",
        "executed_modalities": sorted(set(executed_modalities)),
        "modality_transitions": len(transitions),
        "transition_reasons": [event.route_reason for event in transitions],
        "session_starts": session_starts,
        "desktop_cleanup": desktop_cleanup,
        "browser_cleanup": browser_cleanup,
        "plan_calls": sum(
            1
            for event in events
            if event.event_type is EventType.MODEL_STARTED and event.node_id == "plan"
        ),
    }
