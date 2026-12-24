"""Deterministic scripted provider for offline tests."""

from __future__ import annotations

import json
from pathlib import Path

from virtual_insanity.core.errors import ConfigurationError, ProviderError
from virtual_insanity.models.base import ModelCompletion, ModelProviderDescriptor, ModelRequest

MAX_SCRIPT_BYTES = 1_000_000


def load_script(path: Path) -> list[ModelCompletion]:
    """Read completions from a JSON Lines file. ``provider`` and ``model_id`` may be omitted."""

    try:
        if path.stat().st_size > MAX_SCRIPT_BYTES:
            raise ConfigurationError("script file is too large")
        lines = path.read_text(encoding="utf-8").splitlines()
        identity = {"provider": "scripted", "model_id": "scripted"}
        return [
            ModelCompletion.model_validate({**identity, **json.loads(line)})
            for line in lines
            if line.strip()
        ]
    except (OSError, ValueError, TypeError) as exc:
        raise ConfigurationError(f"invalid script file: {type(exc).__name__}") from exc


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
