"""Versioned local trace events. Default traces exclude objectives and secrets."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator

from virtual_insanity.core.errors import canonical_error_class

_SECRET_LIKE = re.compile(r"(sk-[A-Za-z0-9]+|api_key|password|secret)", re.IGNORECASE)
KNOWN_TOOL_IDS = frozenset(
    {
        "calculator",
        "dataset_lookup",
        "text_transform",
        "inspect_task_data",
        "workspace_list",
        "file_read",
        "pdf_extract",
        "csv_inspect",
        "csv_query",
        "json_query",
        "artifact_write",
        "browser_navigate",
        "browser_observe",
        "browser_click",
        "browser_extract",
        "browser_back",
        "browser_download",
        "desktop_observe",
        "desktop_locate",
        "desktop_click",
        "desktop_type",
        "desktop_key",
        "desktop_scroll",
        "desktop_import_file",
        "desktop_export_file",
        "host_observe",
        "host_click",
        "host_type",
        "host_key",
        "host_scroll",
        "host_focus_app",
        "host_wait",
        "web_search",
        "web_fetch",
        "web_download",
        "excel_inspect",
        "excel_read",
        "excel_query",
        "python_inspect",
        "image_ask",
        "audio_transcribe",
        "unregistered_tool",
    }
)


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
    CONTEXT_SELECTED = "context.selected"
    OPERATION_CANCELLED = "operation.cancelled"
    BUDGET = "budget.consumed"
    WORKSPACE_STARTED = "workspace.started"
    WORKSPACE_COMPLETED = "workspace.completed"
    ARTIFACT_CREATED = "artifact.created"
    ARTIFACT_VERIFIED = "artifact.verified"
    BROWSER_STARTED = "browser.started"
    BROWSER_COMPLETED = "browser.completed"
    BROWSER_FAILED = "browser.failed"
    BROWSER_CLEANUP = "browser.cleanup"
    DESKTOP_STARTED = "desktop.started"
    DESKTOP_COMPLETED = "desktop.completed"
    DESKTOP_FAILED = "desktop.failed"
    DESKTOP_CLEANUP = "desktop.cleanup"
    MODALITY = "modality.transition"
    ROUTING_RECOMMENDED = "routing.recommended"
    RUNTIME_INTERVENTION = "runtime.intervention"
    SESSION_STATE = "session.state"
    SESSION_HINT = "session.hint"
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
    action_id: str | None = None
    decision: str | None = None
    recovery_attempt: int | None = Field(default=None, ge=0)
    budget_name: str | None = None
    budget_used: int | None = Field(default=None, ge=0)
    budget_limit: int | None = Field(default=None, ge=0)
    budget_usage_known: bool | None = None
    verify_outcome: str | None = None
    verification_status: str | None = None
    workspace_id: str | None = None
    artifact_id: str | None = None
    failure_class: str | None = None
    context_item_count: int | None = Field(default=None, ge=0)
    screenshot_ref: str | None = None
    grounding_class: str | None = None
    observation_generation: int | None = Field(default=None, ge=0)
    route_reason: str | None = None
    recommended_modality: str | None = None
    tool_schema_tokens: int | None = Field(default=None, ge=0)
    visible_tool_count: int | None = Field(default=None, ge=0)

    @field_validator("error_class", "failure_class")
    @classmethod
    def canonicalize_errors(cls, value: str | None) -> str | None:
        return canonical_error_class(value)

    @field_validator("tool_id")
    @classmethod
    def canonical_tool(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if value in KNOWN_TOOL_IDS:
            return value
        return "unregistered_tool"

    @field_validator("status", "decision", "verify_outcome", "verification_status", "node_id")
    @classmethod
    def redact_secret_like(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if _SECRET_LIKE.search(value):
            return "redacted"
        return value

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
            "path",
        )
        for key in forbidden:
            payload.pop(key, None)
        for key, item in list(payload.items()):
            if isinstance(item, str) and _SECRET_LIKE.search(item):
                payload[key] = "redacted"
        return payload
