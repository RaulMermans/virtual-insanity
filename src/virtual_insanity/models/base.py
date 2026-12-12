"""Model-provider boundary. No live inference is implemented in Sprint 0."""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, ConfigDict


class ModelProviderDescriptor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    configured: bool
    provider: str | None = None
    model_id: str | None = None
    live_inference_supported: bool = False


class ModelProvider(Protocol):
    def describe(self) -> ModelProviderDescriptor: ...


class UnconfiguredModelProvider:
    """Testable provider that reports configuration without calling a model."""

    def __init__(self, provider: str | None = None, model_id: str | None = None) -> None:
        self._provider = provider
        self._model_id = model_id

    def describe(self) -> ModelProviderDescriptor:
        configured = bool(self._provider and self._model_id)
        return ModelProviderDescriptor(
            configured=configured,
            provider=self._provider,
            model_id=self._model_id,
            live_inference_supported=False,
        )


def provider_from_settings(provider: str | None, model_id: str | None) -> UnconfiguredModelProvider:
    return UnconfiguredModelProvider(provider=provider, model_id=model_id)
