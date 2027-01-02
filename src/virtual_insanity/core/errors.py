"""Typed runtime errors. Fail closed; never swallow operational failures."""

from __future__ import annotations

CANONICAL_ERROR_CLASSES = frozenset(
    {
        "virtual_insanity_error",
        "mission_validation_error",
        "authorization_error",
        "unsupported_execution",
        "configuration_error",
        "trace_storage_error",
        "budget_exceeded",
        "provider_error",
        "provider_timeout",
        "provider_redirect",
        "halo_admission_refused",
        "halo_identity_mismatch",
        "halo_model_unknown",
        "halo_request_unsupported",
        "halo_unauthorized",
        "invalid_model_response",
        "tool_error",
        "rate_limited",
        "invalid_tool_arguments",
        "tool_timeout",
        "tool_div_zero",
        "tool_invalid_expression",
        "tool_unknown_dataset",
        "tool_unknown_key",
        "tool_invalid_task_id",
        "tool_invalid_field",
        "tool_unknown_task",
        "tool_unknown_field",
        "tool_invalid_output",
        "workspace_error",
        "workspace_path_rejected",
        "workspace_limit",
        "workspace_export_partial",
        "missing_evidence",
        "operation_cancelled",
        "recovery_exhausted",
        "stalled_actions",
        "invalid_plan",
        "no_progress",
        "unknown_tool",
        "insufficient_evidence",
        "unverifiable",
        "unsupported_or_unverified",
        "unsupported_modality",
        "live_execution_blocked",
        "capability_unavailable",
        "browser_isolation_blocked",
        "browser_not_authorized",
        "session_state_error",
        "user_takeover",
        "approval_required",
        "unsourced_value",
        "approval_declined",
        "approval_invalid",
        "autonomy_restricted",
        "excluded_app",
        "host_desktop_not_authorized",
        "excluded_domain",
        "browser_profile_rejected",
        "cdp_endpoint_rejected",
        "cdp_unreachable",
        "visual_not_authorized",
        "research_not_authorized",
        "profile_restriction",
        "desktop_transfer_disabled",
        "invalid_coordinates",
        "desktop_error",
        "wrong_field_context",
        "empty_document_save_blocked",
        "duplicate_desktop_action",
        "uncertain_desktop_action",
        "runtime_eval_discrepancy",
        "incomplete_artifact_fields",
        "missing_required_artifact",
        "dialog_still_open",
        "editor_document_empty",
        "unconfirmed_text_entry",
        "missing_visual_interaction",
        "missing_desktop_export",
        "empty_artifact",
        "file_not_found",
        "protocol_repair",
        "runtime_owned_completion",
        "modality_switch_exhausted",
        "modality_oscillation",
        "research_budget_exceeded",
        "network_blocked",
        "search_unconfigured",
        "stale_element",
        "element_not_found",
        "navigation_blocked",
        "download_rejected",
        "browser_error",
        "provider_required",
        "classified_error",
        "AuthorizationError",
        "UnsupportedExecutionError",
        "BudgetExceededError",
        "ProviderError",
        "InvalidModelResponseError",
        "ToolError",
        "WorkspaceError",
        "TraceStorageError",
        "unregistered_tool",
    }
)


def canonical_error_class(raw: str | None) -> str | None:
    if raw is None:
        return None
    if raw in CANONICAL_ERROR_CLASSES:
        return raw
    return "classified_error"


class VirtualInsanityError(Exception):
    """Base error for the Virtual Insanity runtime."""

    code = "virtual_insanity_error"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        if code is not None:
            self.code = code


class MissionValidationError(VirtualInsanityError):
    code = "mission_validation_error"


class AuthorizationError(VirtualInsanityError):
    code = "authorization_error"


class UnsupportedExecutionError(VirtualInsanityError):
    code = "unsupported_execution"


class ConfigurationError(VirtualInsanityError):
    code = "configuration_error"


class TraceStorageError(VirtualInsanityError):
    code = "trace_storage_error"


class BudgetExceededError(VirtualInsanityError):
    code = "budget_exceeded"


class ProviderError(VirtualInsanityError):
    code = "provider_error"


class InvalidModelResponseError(VirtualInsanityError):
    code = "invalid_model_response"


class WorkspaceError(VirtualInsanityError):
    code = "workspace_error"


class ToolError(VirtualInsanityError):
    code = "tool_error"

    def __init__(self, message: str, *, code: str | None = None, recoverable: bool = True) -> None:
        super().__init__(message, code=code)
        self.recoverable = recoverable
