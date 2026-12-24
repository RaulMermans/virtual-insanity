"""Read-only, privacy-safe consumer telemetry derived from local JSONL traces."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from virtual_insanity.core.errors import TraceStorageError
from virtual_insanity.observability.events import EventType, TraceEvent
from virtual_insanity.observability.local_sink import LocalJsonlSink

# The agent graph writes "deny"; live sessions write the policy outcome or the operator's answer.
_DENIALS = frozenset({"deny", "block", "declined", "expired"})


class ToolCallSummary(BaseModel):
    """Redacted summary of a single tool invocation."""

    model_config = ConfigDict(extra="forbid")

    action_id: str | None = None
    tool_id: str
    modality: str | None = None
    status: str
    decision: str | None = None
    duration_ms: float | None = Field(default=None, ge=0)
    error_class: str | None = None


class ResourceUsage(BaseModel):
    """Observed mission resource consumption."""

    model_config = ConfigDict(extra="forbid")

    steps_executed: int = Field(default=0, ge=0)
    duration_ms: float = Field(default=0.0, ge=0)
    model_calls: int = Field(default=0, ge=0)
    tool_calls: int = Field(default=0, ge=0)
    tokens_used: int | None = Field(default=None, ge=0)
    tokens_known: bool = False
    tool_schema_tokens: int | None = Field(default=None, ge=0)


class RunTelemetry(BaseModel):
    """Privacy-safe, read-only execution telemetry for a single mission run."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    trace_ref: str
    event_count: int = Field(default=0, ge=0)
    terminal_status: str | None = None
    verification_status: str | None = None
    verify_outcomes: list[str] = Field(default_factory=list)
    executed_modalities: list[str] = Field(default_factory=list)
    tool_calls: list[ToolCallSummary] = Field(default_factory=list)
    authorization_denials: int = Field(default=0, ge=0)
    failure_categories: list[str] = Field(default_factory=list)
    resource_usage: ResourceUsage = Field(default_factory=ResourceUsage)
    artifact_ids: list[str] = Field(default_factory=list)
    events: list[dict[str, object]] = Field(default_factory=list)


def redacted_trace_ref(run_id: str) -> str:
    """Return a privacy-safe trace identifier without exposing host filesystem paths."""

    return f"trace:{run_id}"


def load_trace_events(run_id: str, traces_dir: Path) -> list[TraceEvent]:
    """Read and validate local JSONL trace events using LocalJsonlSink path containment."""

    sink = LocalJsonlSink(traces_dir, enabled=True)
    path = sink.path_for(run_id)
    if not path.exists():
        raise TraceStorageError(f"trace not found for run_id '{run_id}'")
    if not path.is_file():
        raise TraceStorageError(f"trace path for run_id '{run_id}' is not a regular file")
    events: list[TraceEvent] = []
    try:
        raw_lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise TraceStorageError(f"unable to read trace file: {exc}") from exc
    for line in raw_lines:
        stripped = line.strip()
        if not stripped:
            continue
        try:
            payload = json.loads(stripped)
            events.append(TraceEvent.model_validate(payload))
        except Exception as exc:
            raise TraceStorageError(f"corrupted trace event in {run_id}: {exc}") from exc
    return events


def summarize_trace_events(
    run_id: str,
    events: list[TraceEvent],
    *,
    include_events: bool = True,
) -> RunTelemetry:
    """Aggregate redacted trace events into a consumer-facing RunTelemetry object."""

    terminal_status: str | None = None
    verification_status: str | None = None
    verify_outcomes: list[str] = []
    modalities: list[str] = []
    tool_calls: list[ToolCallSummary] = []
    auth_decisions: dict[str, str] = {}
    auth_denials = 0
    failure_categories: list[str] = []
    artifact_ids: list[str] = []

    model_calls = 0
    total_tool_calls = 0
    tokens_used: int | None = None
    tokens_known = False
    schema_tokens_total = 0
    has_schema_tokens = False
    total_duration_ms = 0.0

    for event in events:
        if event.modality and event.modality not in modalities:
            modalities.append(event.modality)
        if event.event_type is EventType.MISSION_COMPLETED:
            terminal_status = event.status
        elif event.event_type is EventType.MISSION_FAILED:
            terminal_status = terminal_status or event.status
        elif event.event_type is EventType.OPERATION_CANCELLED and event.status == "canceled":
            # A live session ends here. The agent graph writes "cancelled" and then its result.
            terminal_status = event.status
        elif event.event_type is EventType.MODEL_COMPLETED:
            model_calls += 1
            if event.duration_ms is not None:
                total_duration_ms += event.duration_ms
        elif event.event_type is EventType.MODEL_FAILED:
            model_calls += 1
        elif event.event_type is EventType.AUTH_DECISION:
            if event.action_id and event.decision:
                auth_decisions[event.action_id] = event.decision
            if event.decision in _DENIALS:
                auth_denials += 1
        elif event.event_type in {EventType.TOOL_COMPLETED, EventType.TOOL_FAILED}:
            total_tool_calls += 1
            if event.duration_ms is not None:
                total_duration_ms += event.duration_ms
            if event.tool_id:
                tool_calls.append(
                    ToolCallSummary(
                        action_id=event.action_id,
                        tool_id=event.tool_id,
                        modality=event.modality,
                        status=event.status,
                        decision=auth_decisions.get(event.action_id or ""),
                        duration_ms=event.duration_ms,
                        error_class=event.error_class,
                    )
                )
        elif event.event_type is EventType.VERIFY:
            if event.verification_status:
                verification_status = event.verification_status
            if event.verify_outcome and event.verify_outcome not in verify_outcomes:
                verify_outcomes.append(event.verify_outcome)
        elif event.event_type is EventType.BUDGET and event.budget_name == "tokens":
            if event.budget_usage_known and event.budget_used is not None:
                tokens_known = True
                tokens_used = max(tokens_used or 0, event.budget_used)
        elif event.event_type is EventType.CONTEXT_SELECTED:
            if event.tool_schema_tokens is not None:
                has_schema_tokens = True
                schema_tokens_total += event.tool_schema_tokens
        elif (
            event.event_type in {EventType.ARTIFACT_CREATED, EventType.ARTIFACT_VERIFIED}
            and event.artifact_id
            and event.artifact_id not in artifact_ids
        ):
            artifact_ids.append(event.artifact_id)

        for cat in (event.failure_class, event.error_class):
            if cat and cat not in failure_categories:
                failure_categories.append(cat)

    sanitized_events = [event.sanitized_dump() for event in events] if include_events else []
    return RunTelemetry(
        run_id=run_id,
        trace_ref=redacted_trace_ref(run_id),
        event_count=len(events),
        terminal_status=terminal_status,
        verification_status=verification_status,
        verify_outcomes=verify_outcomes,
        executed_modalities=modalities,
        tool_calls=tool_calls,
        authorization_denials=auth_denials,
        failure_categories=failure_categories,
        resource_usage=ResourceUsage(
            steps_executed=0,
            duration_ms=round(total_duration_ms, 2),
            model_calls=model_calls,
            tool_calls=total_tool_calls,
            tokens_used=tokens_used,
            tokens_known=tokens_known,
            tool_schema_tokens=schema_tokens_total if has_schema_tokens else None,
        ),
        artifact_ids=artifact_ids,
        events=sanitized_events,
    )


def read_run_telemetry(
    run_id: str,
    traces_dir: Path,
    *,
    include_events: bool = True,
) -> RunTelemetry:
    """Read and summarize a local run's redacted trace."""

    events = load_trace_events(run_id, traces_dir)
    return summarize_trace_events(run_id, events, include_events=include_events)
