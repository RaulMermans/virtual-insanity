"""Fail-closed authorization. Models propose actions; the runtime authorizes them."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from virtual_insanity.core.contracts import ActionRequest, ExecutionMode, PermissionClass
from virtual_insanity.core.errors import (
    AuthorizationError,
    ConfigurationError,
    UnsupportedExecutionError,
)
from virtual_insanity.paths import default_policy_path
from virtual_insanity.tools.registry import ToolSpec, get_registry

_PERMISSION_RANK = {
    PermissionClass.READ_ONLY: 0,
    PermissionClass.WRITE: 1,
    PermissionClass.EXTERNAL_SIDE_EFFECT: 2,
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
    target = path if path is not None else default_policy_path()
    try:
        raw = yaml.safe_load(target.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ConfigurationError(f"unable to read policy file: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigurationError("policy file must contain a mapping")
    try:
        return ExecutionPolicy.model_validate(raw)
    except Exception as exc:
        raise ConfigurationError(f"invalid policy: {exc}") from exc


def authorize_action(
    action: ActionRequest,
    policy: ExecutionPolicy | None = None,
    *,
    registry: dict[str, ToolSpec] | None = None,
) -> None:
    """Authorize using the policy and trusted registry, never model permission labels."""

    policy = policy or load_policy()
    specs = get_registry() if registry is None else registry

    spec = specs.get(action.tool_id)
    if action.modality not in policy.supported_modalities:
        raise UnsupportedExecutionError(
            f"execution modality {action.modality} is not implemented",
            code="unsupported_modality",
        )
    if spec is None or action.tool_id not in policy.supported_tools:
        raise AuthorizationError(f"tool {action.tool_id} is not authorized")
    if spec.modality != action.modality:
        raise AuthorizationError("tool modality mismatch")
    trusted = spec.permission
    if _PERMISSION_RANK[action.permission] > _PERMISSION_RANK[trusted]:
        raise AuthorizationError("permission escalation denied")
    if trusted is PermissionClass.EXTERNAL_SIDE_EFFECT and not policy.allow_external_side_effects:
        raise AuthorizationError("external side effects are blocked")
    if trusted is PermissionClass.WRITE and policy.default_authority == "read_only":
        raise AuthorizationError("write permission is blocked")


def require_dry_run(dry_run: bool, policy: ExecutionPolicy | None = None) -> None:
    policy = policy or load_policy()
    if dry_run:
        return
    if not policy.allow_non_dry_run:
        raise UnsupportedExecutionError(
            "live execution is not implemented; rerun with --dry-run",
            code="live_execution_blocked",
        )
