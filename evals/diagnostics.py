"""Opt-in local diagnostics for synthetic missions. Never persist chain-of-thought."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from virtual_insanity.models.base import ModelCompletion, ModelProvider, ModelRequest
from virtual_insanity.observability.events import TraceEvent


class DiagnosticProvider:
    """Wraps a provider and records request/response contracts, not private reasoning."""

    def __init__(self, inner: ModelProvider) -> None:
        self._inner = inner
        self.steps: list[dict[str, Any]] = []

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def describe(self) -> Any:
        return self._inner.describe()

    def complete(self, request: ModelRequest) -> ModelCompletion:
        completion = self._inner.complete(request)
        self.steps.append(
            {
                "objective": request.objective,
                "tool_ids": list(request.tool_ids),
                "tool_schemas": request.tools,
                "observations": request.observations,
                "last_error_class": request.last_error_class,
                "last_error_detail": request.last_error_detail,
                "working_state": request.working_state,
                "remaining_steps": request.remaining_steps,
                "remaining_tool_calls": request.remaining_tool_calls,
                "proposal_kind": completion.kind,
                "proposed_tool_id": completion.tool_id,
                "proposed_arguments": completion.arguments,
                "proposed_answer": completion.answer,
                "unsupported": completion.unsupported,
            }
        )
        return completion


def write_diagnostics(
    path: Path,
    *,
    task_id: str,
    protocol: str,
    model_id: str,
    steps: list[dict[str, Any]],
    events: list[TraceEvent],
    grade: dict[str, Any],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    repeats: list[str] = []
    seen: set[str] = set()
    recoveries = 0
    for event in events:
        if event.event_type.value == "recovery.attempted":
            recoveries += 1
        if event.event_type.value == "tool.proposed" and event.tool_id:
            key = str(event.tool_id)
            if key in seen:
                repeats.append(key)
            seen.add(key)
    payload = {
        "task_id": task_id,
        "protocol": protocol,
        "model_id": model_id,
        "note": "synthetic benchmark diagnostics; no chain-of-thought",
        "steps": steps,
        "repeated_tool_ids": repeats,
        "recovery_attempts": recoveries,
        "grade": grade,
        "event_types": [event.event_type.value for event in events],
    }
    path.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")
