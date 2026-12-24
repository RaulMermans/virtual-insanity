"""Runtime-enforced capability profiles for the restricted experimental SDK."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from virtual_insanity.core.contracts import ExecutionMode, MissionRequest
from virtual_insanity.core.errors import (
    AuthorizationError,
    ConfigurationError,
    UnsupportedExecutionError,
)
from virtual_insanity.execution.policy import ExecutionPolicy

RESTRICTED_PREVIEW_TOOLS: tuple[str, ...] = (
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
    "excel_inspect",
    "excel_read",
    "excel_query",
    "python_inspect",
    "image_ask",
    "audio_transcribe",
    "artifact_write",
    "browser_navigate",
    "browser_observe",
    "browser_click",
    "browser_extract",
    "browser_back",
    "browser_download",
)

EXPERIMENTAL_VISUAL_TOOLS: tuple[str, ...] = (
    "desktop_observe",
    "desktop_locate",
    "desktop_click",
    "desktop_type",
    "desktop_key",
    "desktop_scroll",
)

COMMON_DISABLED_CAPABILITIES: tuple[str, ...] = (
    "desktop_artifact_roundtrip",
    "mixed_visual_programmatic_workflows",
    "autonomous_evaluator_recovery",
    "open_internet_browser",
    "research_gateway",
    "host_filesystem_or_desktop_access",
    "arbitrary_code_or_shell_execution",
    "external_side_effects",
)


class SDKProfileName(StrEnum):
    """Canonical public SDK capability profiles."""

    RESTRICTED_PREVIEW = "restricted-preview"
    EXPERIMENTAL_VISUAL = "experimental-visual"


class SDKProfileSpec(BaseModel):
    """Immutable specification of a runtime-enforced SDK capability profile."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: SDKProfileName
    description: str
    experimental: bool
    allowed_modalities: tuple[ExecutionMode, ...]
    allow_workspace_write: bool
    allow_browser: bool
    allow_research: bool = False
    allow_visual: bool
    allow_desktop_interaction: bool
    allow_desktop_transfer: bool = False
    allow_mixed_visual_programmatic: bool = False
    allow_evaluator_recovery: bool = False
    allow_external_side_effects: bool = False
    supported_tools: tuple[str, ...]
    disabled_capabilities: tuple[str, ...]


SDK_PROFILES: dict[SDKProfileName, SDKProfileSpec] = {
    SDKProfileName.RESTRICTED_PREVIEW: SDKProfileSpec(
        name=SDKProfileName.RESTRICTED_PREVIEW,
        description=(
            "Default restricted SDK profile: authorized programmatic tools, explicit-opt-in "
            "workspace artifact I/O, controlled fixture browser, and browser+programmatic hybrids."
        ),
        experimental=False,
        allowed_modalities=(ExecutionMode.PROGRAMMATIC, ExecutionMode.BROWSER),
        allow_workspace_write=True,
        allow_browser=True,
        allow_research=False,
        allow_visual=False,
        allow_desktop_interaction=False,
        allow_desktop_transfer=False,
        allow_mixed_visual_programmatic=False,
        allow_evaluator_recovery=False,
        allow_external_side_effects=False,
        supported_tools=RESTRICTED_PREVIEW_TOOLS,
        disabled_capabilities=(
            "visual_desktop_execution",
            *COMMON_DISABLED_CAPABILITIES,
        ),
    ),
    SDKProfileName.EXPERIMENTAL_VISUAL: SDKProfileSpec(
        name=SDKProfileName.EXPERIMENTAL_VISUAL,
        description=(
            "Explicit opt-in experimental visual profile: isolated Docker desktop observation "
            "and bounded single-step/exact-once graphical interactions on allowlisted targets."
        ),
        experimental=True,
        allowed_modalities=(ExecutionMode.VISUAL,),
        allow_workspace_write=False,
        allow_browser=False,
        allow_research=False,
        allow_visual=True,
        allow_desktop_interaction=True,
        allow_desktop_transfer=False,
        allow_mixed_visual_programmatic=False,
        allow_evaluator_recovery=False,
        allow_external_side_effects=False,
        supported_tools=EXPERIMENTAL_VISUAL_TOOLS,
        disabled_capabilities=(
            "programmatic_execution",
            "browser_execution",
            *COMMON_DISABLED_CAPABILITIES,
        ),
    ),
}


def resolve_sdk_profile(profile: str | SDKProfileName) -> SDKProfileSpec:
    """Resolve a profile name to its immutable runtime specification."""

    if isinstance(profile, SDKProfileName):
        return SDK_PROFILES[profile]
    cleaned = profile.strip().lower()
    try:
        key = SDKProfileName(cleaned)
    except ValueError as exc:
        valid = ", ".join(item.value for item in SDKProfileName)
        raise ConfigurationError(
            f"unknown SDK profile '{profile}'; expected one of: {valid}"
        ) from exc
    return SDK_PROFILES[key]


def intersect_policy_with_profile(
    base_policy: ExecutionPolicy,
    profile: SDKProfileSpec,
) -> ExecutionPolicy:
    """Intersect base policy with profile bounds. Policy overrides can never widen profile."""

    profile_modes = set(profile.allowed_modalities)
    profile_tools = set(profile.supported_tools)
    return ExecutionPolicy(
        version=base_policy.version,
        default_authority=base_policy.default_authority,
        allow_external_side_effects=False,
        allow_non_dry_run=base_policy.allow_non_dry_run,
        allow_workspace_write=bool(
            base_policy.allow_workspace_write and profile.allow_workspace_write
        ),
        allow_browser=bool(base_policy.allow_browser and profile.allow_browser),
        allow_research=False,
        allow_visual=bool(base_policy.allow_visual and profile.allow_visual),
        allow_desktop_interaction=bool(
            base_policy.allow_desktop_interaction and profile.allow_desktop_interaction
        ),
        allow_desktop_transfer=False,
        supported_modalities=[
            mode for mode in base_policy.supported_modalities if mode in profile_modes
        ],
        supported_tools=[tool for tool in base_policy.supported_tools if tool in profile_tools],
        autonomy_mode=base_policy.autonomy_mode,
        allow_credential_access=False,
        allow_host_desktop=False,
        excluded_apps=list(base_policy.excluded_apps),
        excluded_domains=list(base_policy.excluded_domains),
        redact_sensitive_fields=base_policy.redact_sensitive_fields,
        sensitive_field_patterns=list(base_policy.sensitive_field_patterns),
    )


def validate_request_for_profile(
    request: MissionRequest,
    profile: SDKProfileSpec,
    effective_policy: ExecutionPolicy,
) -> MissionRequest:
    """Enforce profile restrictions at mission intake and reject conflicting request flags."""

    # Capabilities unconditionally disabled across all public restricted SDK profiles.
    if request.enable_research or "research" in request.required_capabilities:
        raise UnsupportedExecutionError(
            f"research retrieval is disabled in SDK profile '{profile.name.value}'",
            code="profile_restriction",
        )
    if request.desktop_transfer:
        raise UnsupportedExecutionError(
            f"desktop_transfer is disabled in SDK profile '{profile.name.value}'",
            code="desktop_transfer_disabled",
        )
    if request.acceptance is not None and (
        request.acceptance.require_desktop_import or request.acceptance.require_desktop_export
    ):
        raise UnsupportedExecutionError(
            "desktop artifact round-trip acceptance requirements are disabled "
            "in the restricted SDK",
            code="desktop_transfer_disabled",
        )

    allowed_modes = set(profile.allowed_modalities)

    if request.execution_mode is not None and request.execution_mode not in allowed_modes:
        raise UnsupportedExecutionError(
            f"execution_mode '{request.execution_mode.value}' is not permitted by profile "
            f"'{profile.name.value}'",
            code="profile_restriction",
        )

    if request.allowed_modalities is not None:
        disallowed = [m.value for m in request.allowed_modalities if m not in allowed_modes]
        if disallowed:
            raise UnsupportedExecutionError(
                f"allowed_modalities {disallowed} are not permitted by profile "
                f"'{profile.name.value}'",
                code="profile_restriction",
            )

    for cap in request.required_capabilities:
        if cap in {m.value for m in ExecutionMode} and ExecutionMode(cap) not in allowed_modes:
            raise UnsupportedExecutionError(
                f"required capability '{cap}' is not permitted by profile '{profile.name.value}'",
                code="profile_restriction",
            )

    if profile.name is SDKProfileName.RESTRICTED_PREVIEW:
        if (
            request.enable_visual
            or request.visual_only
            or request.visual_apps
            or request.visual_mission is not None
            or (request.acceptance is not None and request.acceptance.require_visual_interaction)
        ):
            raise UnsupportedExecutionError(
                "visual desktop execution requires explicit opt-in with profile "
                "'experimental-visual'",
                code="profile_restriction",
            )
        if request.browser_requested():
            if not effective_policy.allow_browser:
                raise AuthorizationError(
                    "browser execution is blocked by the effective policy",
                    code="browser_not_authorized",
                )
            if not request.fixture_root:
                raise UnsupportedExecutionError(
                    "unrestricted browser access is disabled; provide an explicit fixture_root",
                    code="profile_restriction",
                )
        if (request.workspace_write or request.output_dir) and (
            not effective_policy.allow_workspace_write
        ):
            raise AuthorizationError(
                "workspace writes are blocked by the effective policy",
                code="authorization_error",
            )
        # Ensure allowed_modalities is explicitly bounded to profile modalities.
        if request.allowed_modalities is None:
            bounded_modes = [ExecutionMode.PROGRAMMATIC]
            if request.browser_requested():
                bounded_modes.append(ExecutionMode.BROWSER)
            return request.model_copy(update={"allowed_modalities": bounded_modes})
        return request

    # experimental-visual profile
    if request.browser_requested() or request.fixture_root is not None:
        raise UnsupportedExecutionError(
            "browser execution is disabled in profile 'experimental-visual'",
            code="profile_restriction",
        )
    if request.workspace_write or request.output_dir or request.input_paths:
        raise UnsupportedExecutionError(
            "programmatic workspace I/O and visual+programmatic workflows are disabled in "
            "profile 'experimental-visual'",
            code="profile_restriction",
        )
    if not request.dry_run:
        if not effective_policy.allow_visual or not effective_policy.allow_desktop_interaction:
            raise AuthorizationError(
                "visual desktop execution is blocked by the effective policy",
                code="visual_not_authorized",
            )
        if not request.visual_apps and request.visual_mission is None:
            raise UnsupportedExecutionError(
                "experimental-visual requires an explicit bounded target via visual_apps "
                "or visual_mission; unrestricted natural-language desktop missions are disabled",
                code="profile_restriction",
            )
        return request.model_copy(
            update={
                "enable_visual": True,
                "visual_only": True,
                "allowed_modalities": [ExecutionMode.VISUAL],
            }
        )
    return request
