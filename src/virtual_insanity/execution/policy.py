"""Fail-closed authorization. Models propose actions; the runtime authorizes them."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field

from virtual_insanity.core.contracts import ActionRequest, ExecutionMode
from virtual_insanity.core.errors import (
    AuthorizationError,
    ConfigurationError,
    UnsupportedExecutionError,
)

EMBEDDED_POLICY: dict[str, Any] = {
    "version": 1,
    "default_authority": "read_only",
    "allow_external_side_effects": False,
    "allow_non_dry_run": False,
    "supported_modalities": [],
    "supported_tools": [],
}


class ExecutionPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = 1
    default_authority: str = "read_only"
    allow_external_side_effects: bool = False
    allow_non_dry_run: bool = False
    supported_modalities: list[ExecutionMode] = Field(default_factory=list)
    supported_tools: list[str] = Field(default_factory=list)


def load_policy(path: Path | None = None) -> ExecutionPolicy:
    if path is None:
        return ExecutionPolicy.model_validate(EMBEDDED_POLICY)
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ConfigurationError(f"unable to read policy file: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigurationError("policy file must contain a mapping")
    try:
        return ExecutionPolicy.model_validate(raw)
    except Exception as exc:
        raise ConfigurationError(f"invalid policy: {exc}") from exc


def authorize_action(action: ActionRequest, policy: ExecutionPolicy | None = None) -> None:
    """Reject every real action in Sprint 0. No adapter is implemented."""

    policy = policy or load_policy()
    if action.modality not in policy.supported_modalities:
        raise UnsupportedExecutionError(
            f"execution modality {action.modality} is not implemented",
            code="unsupported_modality",
        )
    if action.tool_id not in policy.supported_tools:
        raise AuthorizationError(f"tool {action.tool_id} is not authorized")
    if (
        action.permission.value != policy.default_authority
        and not policy.allow_external_side_effects
    ):
        raise AuthorizationError("external side effects are blocked")
    raise AuthorizationError("no execution adapter is registered")


def require_dry_run(dry_run: bool, policy: ExecutionPolicy | None = None) -> None:
    policy = policy or load_policy()
    if dry_run:
        return
    if not policy.allow_non_dry_run:
        raise UnsupportedExecutionError(
            "live execution is not implemented; rerun with --dry-run",
            code="live_execution_blocked",
        )
