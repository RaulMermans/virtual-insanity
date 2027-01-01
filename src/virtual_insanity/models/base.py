"""Model-provider invocation contract."""

from __future__ import annotations

from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from virtual_insanity.core.errors import ProviderError


class ModelProviderDescriptor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    configured: bool
    reachable: bool = False
    operational: bool = False
    provider: str | None = None
    model_id: str | None = None
    live_inference_supported: bool = False
    capabilities: tuple[str, ...] = ()
    digest: str | None = None


class ModelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str
    objective: str
    timeout_seconds: float = Field(gt=0)
    tool_ids: list[str] = Field(default_factory=list)
    tools: list[dict[str, Any]] = Field(default_factory=list)
    observations: list[dict[str, Any]] = Field(default_factory=list)
    last_error_class: str | None = None
    last_error_detail: str | None = None
    max_output_tokens: int | None = Field(default=None, ge=1)
    remaining_tokens: int | None = Field(default=None, ge=0)
    remaining_steps: int | None = Field(default=None, ge=0)
    remaining_tool_calls: int | None = Field(default=None, ge=0)
    working_state: dict[str, Any] | None = None
    output_schema: dict[str, Any] | None = None
    capabilities: dict[str, Any] = Field(default_factory=dict)
    current_page: dict[str, Any] | None = None
    retained_facts: list[dict[str, Any]] = Field(default_factory=list)
    prompt_role: Literal["act", "plan", "replan", "repair"] = "act"
    mission_plan: dict[str, Any] | None = None
    active_subgoal: dict[str, Any] | None = None
    # Live sessions act on a screen, so their finish labels mean something else than an answer's.
    finish_description: str | None = None
    # Accept nothing but one action that matches its tool's schema. Providers enforce it where the
    # model server can; the runtime validates the action again either way.
    structured: bool = False


class ModelCompletion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["tool", "finish", "invalid", "plan"]
    provider: str
    model_id: str
    tool_id: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)
    answer: str | None = None
    unsupported: bool = False
    disposition: str | None = None
    permission: str | None = None
    prompt_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int | None = Field(default=None, ge=0)
    usage_known: bool = False
    plan: dict[str, Any] | None = None


class ModelProvider(Protocol):
    def describe(self) -> ModelProviderDescriptor: ...

    def complete(self, request: ModelRequest) -> ModelCompletion: ...


def sanitize_provider_error(exc: BaseException) -> ProviderError:
    if isinstance(exc, ProviderError):
        return ProviderError(str(exc), code=exc.code)
    name = type(exc).__name__
    if "timeout" in name.lower() or "timed out" in str(exc).lower():
        return ProviderError("provider timed out", code="provider_timeout")
    return ProviderError(f"provider failed ({name})")


class UnconfiguredModelProvider:
    """Reports configuration without invoking a model."""

    def __init__(self, provider: str | None = None, model_id: str | None = None) -> None:
        self._provider = provider
        self._model_id = model_id

    def describe(self) -> ModelProviderDescriptor:
        configured = bool(self._provider and self._model_id)
        return ModelProviderDescriptor(
            configured=configured,
            reachable=False,
            operational=False,
            provider=self._provider,
            model_id=self._model_id,
            live_inference_supported=False,
        )

    def complete(self, request: ModelRequest) -> ModelCompletion:
        raise ProviderError("no model provider is configured")


def provider_from_settings(provider: str | None, model_id: str | None) -> UnconfiguredModelProvider:
    return UnconfiguredModelProvider(provider=provider, model_id=model_id)
