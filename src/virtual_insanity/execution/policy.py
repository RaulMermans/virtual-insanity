"""Fail-closed authorization. Models propose actions; the runtime authorizes them."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from virtual_insanity.core.contracts import ActionRequest, ExecutionMode, PermissionClass
from virtual_insanity.core.errors import (
    AuthorizationError,
    ConfigurationError,
    UnsupportedExecutionError,
)
from virtual_insanity.execution.autonomy import (
    ActionTarget,
    AutonomyMode,
    Outcome,
    classify_action,
    decide,
    normalize_domain,
    normalize_text,
    registry_action_kind,
)
from virtual_insanity.tools.registry import (
    DESKTOP_TRANSFER_TOOLS,
    RESEARCH_TOOLS,
    ToolSpec,
    get_registry,
)
from virtual_insanity.tools.schema import format_validation_error

_PERMISSION_RANK = {
    PermissionClass.READ_ONLY: 0,
    PermissionClass.WRITE: 1,
    PermissionClass.DESKTOP_INTERACTION: 1,
    PermissionClass.EXTERNAL_SIDE_EFFECT: 2,
}


class ExecutionPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = 1
    default_authority: str = "read_only"
    allow_external_side_effects: bool = False
    allow_non_dry_run: bool = False
    allow_workspace_write: bool = False
    allow_browser: bool = False
    allow_research: bool = False
    allow_visual: bool = False
    allow_desktop_interaction: bool = False
    allow_desktop_transfer: bool = False
    supported_modalities: list[ExecutionMode] = Field(default_factory=list)
    supported_tools: list[str] = Field(default_factory=list)
    # ``drive`` is the behavior that existed before autonomy modes.
    autonomy_mode: AutonomyMode = AutonomyMode.DRIVE
    allow_credential_access: bool = False
    allow_host_desktop: bool = False
    excluded_apps: list[str] = Field(default_factory=list)
    excluded_domains: list[str] = Field(default_factory=list)
    redact_sensitive_fields: bool = True
    sensitive_field_patterns: list[str] = Field(default_factory=list)

    @field_validator("excluded_apps", "sensitive_field_patterns")
    @classmethod
    def terms_must_match_something(cls, value: list[str]) -> list[str]:
        if any(not normalize_text(item) for item in value):
            raise ValueError("entries must contain at least one letter or digit")
        return value

    @field_validator("excluded_domains")
    @classmethod
    def domains_must_be_hosts(cls, value: list[str]) -> list[str]:
        return [normalize_domain(item) for item in value]


def load_policy(path: Path | None = None) -> ExecutionPolicy:
    if path is None:
        from virtual_insanity.config import load_settings

        path = load_settings().resolved_policy_path()
    target = path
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


def _authorize_autonomy(action: ActionRequest, spec: ToolSpec, policy: ExecutionPolicy) -> None:
    """Apply the policy's mode and exclusions to a path that has no human to ask."""

    url = action.arguments.get("url")
    target = ActionTarget(domain=url) if isinstance(url, str) else None
    descriptor = classify_action(
        action.tool_id,
        action.arguments,
        registry_action_kind(action.tool_id, spec.permission.value),
        target,
    )
    # In drive the permission checks above already ran; only exclusions remain. A click whose
    # target is unknown here keeps its existing behavior instead of being reclassified.
    decision = decide(descriptor, policy, policy.autonomy_mode, approved=False)
    if decision.outcome is Outcome.EXECUTE or (
        policy.autonomy_mode is AutonomyMode.DRIVE and decision.code == "autonomy_restricted"
    ):
        return
    raise AuthorizationError(decision.reason, code=decision.code or "autonomy_restricted")


def authorize_action(
    action: ActionRequest,
    policy: ExecutionPolicy | None = None,
    *,
    registry: dict[str, ToolSpec] | None = None,
    workspace_write: bool = False,
    enabled_modalities: set[ExecutionMode] | None = None,
    research_enabled: bool = False,
    desktop_interaction_enabled: bool = False,
    desktop_transfer_enabled: bool = False,
) -> None:
    """Authorize using the policy and trusted registry, never model permission labels."""

    policy = policy or load_policy()
    specs = get_registry() if registry is None else registry

    spec = specs.get(action.tool_id)
    enabled = enabled_modalities or {ExecutionMode.PROGRAMMATIC}
    if action.modality not in enabled:
        raise UnsupportedExecutionError(
            f"execution modality {action.modality} is not enabled for this mission",
            code="capability_unavailable",
        )
    if action.modality not in policy.supported_modalities:
        raise UnsupportedExecutionError(
            f"execution modality {action.modality} is not implemented",
            code="unsupported_modality",
        )
    if action.modality is ExecutionMode.BROWSER and not policy.allow_browser:
        raise UnsupportedExecutionError(
            "browser execution is not authorized by policy",
            code="browser_not_authorized",
        )
    if action.modality is ExecutionMode.VISUAL and not policy.allow_visual:
        raise UnsupportedExecutionError(
            "visual execution is not authorized by policy",
            code="visual_not_authorized",
        )
    if spec is None or action.tool_id not in policy.supported_tools:
        raise AuthorizationError(f"tool {action.tool_id} is not authorized")
    if action.tool_id in RESEARCH_TOOLS:
        if not policy.allow_research:
            raise AuthorizationError("research is not authorized by policy")
        if not research_enabled:
            raise AuthorizationError("research is not enabled for this mission")
    if action.tool_id in DESKTOP_TRANSFER_TOOLS:
        if not policy.allow_desktop_transfer:
            raise AuthorizationError("desktop artifact transfer is not authorized by policy")
        if not desktop_transfer_enabled:
            raise AuthorizationError("desktop artifact transfer is not enabled for this mission")
    if spec.modality != action.modality:
        raise AuthorizationError("tool modality mismatch")
    trusted = spec.permission
    if _PERMISSION_RANK[action.permission] > _PERMISSION_RANK[trusted]:
        raise AuthorizationError("permission escalation denied")
    if trusted is PermissionClass.EXTERNAL_SIDE_EFFECT and not policy.allow_external_side_effects:
        raise AuthorizationError("external side effects are blocked")
    if trusted is PermissionClass.WRITE and (
        not policy.allow_workspace_write or not workspace_write
    ):
        raise AuthorizationError("write permission is blocked")
    if trusted is PermissionClass.DESKTOP_INTERACTION and (
        not policy.allow_desktop_interaction or not desktop_interaction_enabled
    ):
        raise AuthorizationError("desktop interaction is blocked")
    try:
        spec.input_schema.model_validate(action.arguments)
    except ValidationError as exc:
        # Still refused; the code and detail let the model repair its arguments.
        raise AuthorizationError(
            format_validation_error(exc), code="invalid_tool_arguments"
        ) from exc
    _authorize_autonomy(action, spec, policy)


def require_dry_run(dry_run: bool, policy: ExecutionPolicy | None = None) -> None:
    policy = policy or load_policy()
    if dry_run:
        return
    if not policy.allow_non_dry_run:
        raise UnsupportedExecutionError(
            "live execution is not implemented; rerun with --dry-run",
            code="live_execution_blocked",
        )


def effective_policy(path: Path | None = None) -> ExecutionPolicy:
    return load_policy(path)
