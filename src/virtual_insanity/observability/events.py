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
        )
        for key in forbidden:
            payload.pop(key, None)
        return payload
