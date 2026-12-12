"""Typed runtime errors. Fail closed; never swallow operational failures."""

from __future__ import annotations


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


class ToolError(VirtualInsanityError):
    code = "tool_error"

    def __init__(self, message: str, *, code: str | None = None, recoverable: bool = True) -> None:
        super().__init__(message, code=code)
        self.recoverable = recoverable
