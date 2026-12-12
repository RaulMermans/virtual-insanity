"""Deterministic scripted provider for offline tests."""

from __future__ import annotations

from virtual_insanity.core.errors import ProviderError
from virtual_insanity.models.base import ModelCompletion, ModelProviderDescriptor, ModelRequest


class ScriptedProvider:
    def __init__(self, completions: list[ModelCompletion] | None = None) -> None:
        self._completions = list(completions or [])
        self.calls = 0

    def describe(self) -> ModelProviderDescriptor:
        return ModelProviderDescriptor(
            configured=True,
            reachable=True,
            operational=True,
            provider="scripted",
            model_id="scripted",
            live_inference_supported=False,
            capabilities=("structured_actions",),
        )

    def complete(self, request: ModelRequest) -> ModelCompletion:
        if not self._completions:
            raise ProviderError("scripted provider has no remaining completions")
        self.calls += 1
        return self._completions.pop(0)
