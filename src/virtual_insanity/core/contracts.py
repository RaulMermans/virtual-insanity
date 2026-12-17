"""External validation contracts for missions and execution adapters."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from virtual_insanity.core.errors import MissionValidationError

RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{7,63}$")
SAFE_METADATA_KEYS = frozenset({"source", "label", "task_id", "suite", "split"})
MAX_OBJECTIVE_LENGTH = 8_192
GRADER_ID_PATTERN = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
MAX_METADATA_VALUE_LENGTH = 128
MAX_INPUT_PATHS = 32


class ExecutionMode(StrEnum):
    """Stable identifiers for adapters. Visual is an opt-in isolated desktop modality."""

    PROGRAMMATIC = "programmatic"
    BROWSER = "browser"
    VISUAL = "visual"


class FinishDisposition(StrEnum):
    """Trusted terminal outcome. Missing disposition is never treated as success."""

    ANSWER_PRODUCED = "answer_produced"
    OBJECTIVE_COMPLETED = "objective_completed"
    CAPABILITY_UNAVAILABLE = "capability_unavailable"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    EXECUTION_BLOCKED = "execution_blocked"


KNOWN_CAPABILITIES = frozenset({"programmatic", "browser", "visual", "research"})


class TerminalStatus(StrEnum):
    DRY_RUN_COMPLETED = "dry_run_completed"
    SUCCEEDED = "succeeded"
    COMPLETED = "completed"
    FAILED = "failed"
    REJECTED = "rejected"
    BLOCKED = "blocked"


class VerificationStatus(StrEnum):
    NOT_APPLICABLE = "not_applicable"
    UNVERIFIED = "unverified"
    VERIFIED = "verified"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    UNVERIFIABLE = "unverifiable"
    UNSUPPORTED = "unsupported"


class OutputContract(BaseModel):
    """Caller-provided finish/artifact shape. Never includes expected answers."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["number", "text", "list", "object", "date", "name"] = "text"
    fields: list[str] = Field(default_factory=list)
    artifact_fields: list[str] = Field(default_factory=list)

    @field_validator("fields", "artifact_fields")
    @classmethod
    def identifier_fields(cls, value: list[str]) -> list[str]:
        if len(value) > 16:
            raise ValueError("too many output fields")
        cleaned: list[str] = []
        for item in value:
            name = item.strip()
            if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", name):
                raise ValueError("output field names must be identifiers")
            cleaned.append(name)
        return cleaned


class AnswerAcceptance(BaseModel):
    """Trusted acceptance criteria. Never supplied by the model."""

    model_config = ConfigDict(extra="forbid")

    exact: str | None = Field(default=None, max_length=4096)
    number: float | None = None
    tolerance: float = Field(default=1e-6, ge=0)
    required_artifact_name: str | None = Field(default=None, max_length=128)
    required_artifact_contains: list[str] = Field(default_factory=list)
    require_desktop_import: bool = False
    require_desktop_export: bool = False
    require_visual_interaction: bool = False


class PermissionClass(StrEnum):
    READ_ONLY = "read_only"
    WRITE = "write"
    DESKTOP_INTERACTION = "desktop_interaction"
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
    allowed_modalities: list[ExecutionMode] | None = None
    max_steps: int = Field(default=8, ge=1, le=32)
    timeout_seconds: float = Field(default=30.0, gt=0, le=300.0)
    max_model_calls: int = Field(default=8, ge=1, le=32)
    max_tool_calls: int = Field(default=8, ge=1, le=32)
    max_tokens: int = Field(default=32_768, ge=1, le=200_000)
    metadata: dict[str, str] = Field(default_factory=dict)
    dry_run: bool = True
    input_paths: list[str] = Field(default_factory=list)
    output_dir: str | None = None
    workspace_write: bool = False
    enable_browser: bool = False
    enable_research: bool = False
    enable_visual: bool = False
    desktop_transfer: bool = False
    adaptive_routing: bool = False
    visual_only: bool = False
    visual_apps: list[str] = Field(default_factory=list)
    visual_mission: str | None = None
    visual_layout_seed: int = Field(default=1, ge=0, le=1_000_000)
    fixture_root: str | None = None
    required_capabilities: list[str] = Field(default_factory=list)
    acceptance: AnswerAcceptance | None = None
    grader_id: str | None = None
    output_schema: OutputContract | None = None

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

    @field_validator("input_paths")
    @classmethod
    def input_paths_bounded(cls, value: list[str]) -> list[str]:
        if len(value) > MAX_INPUT_PATHS:
            raise ValueError(f"at most {MAX_INPUT_PATHS} input files")
        cleaned: list[str] = []
        for item in value:
            text = item.strip()
            if not text or "\x00" in text:
                raise ValueError("input path is empty or invalid")
            cleaned.append(text)
        return cleaned

    @field_validator("grader_id")
    @classmethod
    def grader_id_shape(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not GRADER_ID_PATTERN.fullmatch(value):
            raise ValueError("grader_id must be a lowercase identifier")
        return value

    @field_validator("required_capabilities")
    @classmethod
    def known_capabilities(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in value:
            name = item.strip().lower()
            if name not in KNOWN_CAPABILITIES:
                raise ValueError(f"unknown capability: {item}")
            if name not in cleaned:
                cleaned.append(name)
        return cleaned

    @field_validator("visual_apps")
    @classmethod
    def visual_apps_allowlist(cls, value: list[str]) -> list[str]:
        allowed = {"fixture", "editor", "galculator", "mousepad"}
        cleaned: list[str] = []
        for item in value:
            name = item.strip().lower()
            if name not in allowed:
                raise ValueError(f"visual app is not allowlisted: {item}")
            if name not in cleaned:
                cleaned.append(name)
        return cleaned

    @field_validator("visual_mission")
    @classmethod
    def visual_mission_shape(cls, value: str | None) -> str | None:
        if value is None:
            return None
        name = value.strip().lower()
        allowed = {
            "click",
            "type",
            "menu",
            "similar",
            "calc",
            "dialog",
            "workflow",
            "demo",
            "editor",
        }
        if name not in allowed:
            raise ValueError("visual_mission is not allowlisted")
        return name

    @field_validator("fixture_root")
    @classmethod
    def fixture_root_shape(cls, value: str | None) -> str | None:
        if value is None:
            return None
        text = value.strip()
        if not text or "\x00" in text:
            raise ValueError("fixture_root is empty or invalid")
        return text

    def browser_requested(self) -> bool:
        if self.enable_browser or self.execution_mode is ExecutionMode.BROWSER:
            return True
        return "browser" in self.required_capabilities

    def research_requested(self) -> bool:
        return self.enable_research or "research" in self.required_capabilities

    def visual_requested(self) -> bool:
        if self.enable_visual or self.visual_only:
            return True
        if self.execution_mode is ExecutionMode.VISUAL:
            return True
        return "visual" in self.required_capabilities

    @model_validator(mode="after")
    def assign_run_id(self) -> Self:
        if self.run_id is None:
            object.__setattr__(self, "run_id", str(uuid.uuid4()))
        if self.output_dir:
            object.__setattr__(self, "workspace_write", True)
        if self.visual_only:
            object.__setattr__(self, "enable_visual", True)
            object.__setattr__(self, "workspace_write", False)
            object.__setattr__(self, "enable_browser", False)
            object.__setattr__(self, "enable_research", False)
            object.__setattr__(self, "output_dir", None)
            object.__setattr__(self, "allowed_modalities", [ExecutionMode.VISUAL])
        if self.allowed_modalities is not None:
            if not self.allowed_modalities or len(set(self.allowed_modalities)) != len(
                self.allowed_modalities
            ):
                raise ValueError("allowed_modalities must be a nonempty set of modalities")
            required_modes = {
                ExecutionMode(name)
                for name in self.required_capabilities
                if name in {mode.value for mode in ExecutionMode}
            }
            if self.execution_mode is not None:
                required_modes.add(self.execution_mode)
            if not required_modes.issubset(set(self.allowed_modalities)):
                raise ValueError("required modality is excluded by allowed_modalities")
            if (
                "research" in self.required_capabilities
                and ExecutionMode.PROGRAMMATIC not in self.allowed_modalities
            ):
                raise ValueError("required research needs programmatic modality")
        return self

    def require_run_id(self) -> str:
        if self.run_id is None:
            raise MissionValidationError("run_id missing after validation")
        return self.run_id


class MissionError(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    message: str


class ArtifactRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    artifact_id: str
    relative_path: str
    content_type: str
    size_bytes: int = Field(ge=0)
    sha256: str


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
    verification_status: VerificationStatus = VerificationStatus.NOT_APPLICABLE
    artifacts: list[ArtifactRef] = Field(default_factory=list)
    workspace_id: str | None = None
    execution_complete: bool = False
    answer_generated: bool = False
    evidence_grounded: bool = False
    artifact_integrity: bool | None = None
    objective_correct: bool | None = None
    finish_disposition: FinishDisposition | None = None

    @model_validator(mode="after")
    def dry_run_status_consistency(self) -> Self:
        if self.dry_run and self.status == TerminalStatus.SUCCEEDED:
            raise ValueError("dry-run completion must not use succeeded")
        if not self.dry_run and self.status == TerminalStatus.DRY_RUN_COMPLETED:
            raise ValueError("live execution must not use dry_run_completed")
        if self.status == TerminalStatus.SUCCEEDED and self.verification_status not in {
            VerificationStatus.VERIFIED,
            VerificationStatus.NOT_APPLICABLE,
        }:
            raise ValueError("succeeded requires verified evidence")
        return self


class ActionRequest(BaseModel):
    """Adapter intake. Permission labels never escalate past the trusted registry."""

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
