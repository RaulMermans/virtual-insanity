"""External validation contracts for missions and future execution adapters."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from virtual_insanity.core.errors import MissionValidationError

RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{7,63}$")
SAFE_METADATA_KEYS = frozenset({"source", "label", "task_id", "suite"})
MAX_OBJECTIVE_LENGTH = 8_192
MAX_METADATA_VALUE_LENGTH = 128


class ExecutionMode(StrEnum):
    """Stable identifiers for future adapters. None are implemented in Sprint 0."""

    PROGRAMMATIC = "programmatic"
    BROWSER = "browser"
    VISUAL = "visual"


class TerminalStatus(StrEnum):
    DRY_RUN_COMPLETED = "dry_run_completed"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    REJECTED = "rejected"
    BLOCKED = "blocked"


class PermissionClass(StrEnum):
    READ_ONLY = "read_only"
    WRITE = "write"
    EXTERNAL_SIDE_EFFECT = "external_side_effect"


class ActionStatus(StrEnum):
    PROPOSED = "proposed"
    AUTHORIZED = "authorized"
    DENIED = "denied"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    BLOCKED = "blocked"


class MissionRequest(BaseModel):
    """Validated mission intake. Run identifiers are generated internally by default."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    objective: str = Field(min_length=1, max_length=MAX_OBJECTIVE_LENGTH)
    run_id: str | None = None
    execution_mode: ExecutionMode | None = None
    max_steps: int = Field(default=8, ge=1, le=32)
    timeout_seconds: float = Field(default=30.0, gt=0, le=300.0)
    max_model_calls: int = Field(default=8, ge=1, le=32)
    max_tool_calls: int = Field(default=8, ge=1, le=32)
    max_tokens: int = Field(default=8192, ge=1, le=200_000)
    metadata: dict[str, str] = Field(default_factory=dict)
    dry_run: bool = True

    @field_validator("objective")
    @classmethod
    def objective_must_be_non_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("objective must not be empty")
        return value.strip()

    @field_validator("run_id")
    @classmethod
    def run_id_shape(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not RUN_ID_PATTERN.fullmatch(value):
            raise ValueError("run_id must be 8-64 URL-safe characters")
        return value

    @field_validator("metadata")
    @classmethod
    def metadata_allowlist(cls, value: dict[str, str]) -> dict[str, str]:
        unsafe = set(value) - SAFE_METADATA_KEYS
        if unsafe:
            raise ValueError(f"metadata keys not allowed: {sorted(unsafe)}")
        for key, item in value.items():
            if not item or len(item) > MAX_METADATA_VALUE_LENGTH:
                raise ValueError(f"metadata.{key} is empty or too long")
            lowered = item.lower()
            if any(token in lowered for token in ("sk-", "api_key", "password", "secret")):
                raise ValueError("metadata must not contain secret-like values")
        return value

    @model_validator(mode="after")
    def assign_run_id(self) -> Self:
        if self.run_id is None:
            object.__setattr__(self, "run_id", str(uuid.uuid4()))
        return self

    def require_run_id(self) -> str:
        if self.run_id is None:
            raise MissionValidationError("run_id missing after validation")
        return self.run_id


class MissionError(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    message: str


class MissionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str
    status: TerminalStatus
    output: dict[str, Any] = Field(default_factory=dict)
    error: MissionError | None = None
    steps_executed: int = Field(ge=0)
    started_at: datetime
    completed_at: datetime
    duration_ms: float = Field(ge=0)
    dry_run: bool

    @model_validator(mode="after")
    def dry_run_status_consistency(self) -> Self:
        if self.dry_run and self.status == TerminalStatus.SUCCEEDED:
            raise ValueError("dry-run completion must not use succeeded")
        if not self.dry_run and self.status == TerminalStatus.DRY_RUN_COMPLETED:
            raise ValueError("live execution must not use dry_run_completed")
        return self


class ActionRequest(BaseModel):
    """Future adapter intake. Sprint 0 only validates and rejects execution."""

    model_config = ConfigDict(extra="forbid")

    action_id: str = Field(min_length=1, max_length=64)
    modality: ExecutionMode
    tool_id: str = Field(min_length=1, max_length=64)
    arguments: dict[str, Any] = Field(default_factory=dict)
    permission: PermissionClass = PermissionClass.READ_ONLY


class ActionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_id: str
    modality: ExecutionMode
    tool_id: str
    status: ActionStatus
    output: dict[str, Any] | None = None
    error: MissionError | None = None


def utcnow() -> datetime:
    return datetime.now(UTC)


def parse_mission_request(payload: dict[str, Any]) -> MissionRequest:
    try:
        return MissionRequest.model_validate(payload)
    except Exception as exc:
        raise MissionValidationError(str(exc)) from exc
