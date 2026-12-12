"""Versioned local trace events. Default traces exclude objectives and secrets."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class EventType(StrEnum):
    MISSION_STARTED = "mission.started"
    MISSION_VALIDATED = "mission.validated"
    GRAPH_STARTED = "graph.started"
    NODE_STARTED = "node.started"
    NODE_COMPLETED = "node.completed"
    NODE_FAILED = "node.failed"
    MODEL_STARTED = "model.started"
    MODEL_COMPLETED = "model.completed"
    MODEL_FAILED = "model.failed"
    TOOL_PROPOSED = "tool.proposed"
    AUTH_DECISION = "authorization.decision"
    TOOL_STARTED = "tool.started"
    TOOL_COMPLETED = "tool.completed"
    TOOL_FAILED = "tool.failed"
    RECOVERY = "recovery.attempted"
    VERIFY = "verification.completed"
    BUDGET = "budget.consumed"
    MISSION_COMPLETED = "mission.completed"
    MISSION_FAILED = "mission.failed"


class TraceEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = Field(default="1", pattern=r"^1$")
    event_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    run_id: str
    event_type: EventType
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    node_id: str | None = None
    modality: str | None = None
    status: str
    duration_ms: float | None = Field(default=None, ge=0)
    error_class: str | None = None
    provider: str | None = None
    model_id: str | None = None
    tool_id: str | None = None
    decision: str | None = None
    recovery_attempt: int | None = Field(default=None, ge=0)
    budget_name: str | None = None
    budget_used: int | None = Field(default=None, ge=0)
    budget_limit: int | None = Field(default=None, ge=0)
    verify_outcome: str | None = None

    def sanitized_dump(self) -> dict[str, object]:
        payload = self.model_dump(mode="json")
        forbidden = (
            "objective",
            "prompt",
            "arguments",
            "screenshot",
            "api_key",
            "password",
            "secret",
            "output",
            "content",
        )
        for key in forbidden:
            payload.pop(key, None)
        return payload
