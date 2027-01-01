"""Provider factory. Cloud inference is explicit and disabled by default."""

from __future__ import annotations

from virtual_insanity.config import Settings
from virtual_insanity.core.errors import ConfigurationError
from virtual_insanity.models.base import ModelCompletion, ModelProvider, UnconfiguredModelProvider
from virtual_insanity.models.halo import DEFAULT_HALO_URL, HaloProvider
from virtual_insanity.models.ollama import DEFAULT_OLLAMA_URL, OllamaProvider
from virtual_insanity.models.scripted import ScriptedProvider

CLOUD_PROVIDERS = frozenset(
    {"openai", "anthropic", "azure", "groq", "together", "litellm", "cloud"}
)


def provider_from_settings(
    settings: Settings,
    *,
    provider_name: str | None = None,
    script: list[ModelCompletion] | None = None,
) -> ModelProvider:
    """Build the configured provider. ``script`` is only used by ``scripted``."""

    name = (provider_name or settings.model_provider or "").strip().lower() or None
    model_id = settings.model_id
    if name is None:
        return UnconfiguredModelProvider()
    if name in CLOUD_PROVIDERS:
        if not settings.allow_cloud_inference:
            raise ConfigurationError("cloud inference is disabled")
        raise ConfigurationError("cloud inference is not implemented")
    if name == "scripted":
        return ScriptedProvider(script)
    if name == "ollama":
        if not model_id:
            raise ConfigurationError("VI_MODEL_ID is required for the ollama provider")
        base = settings.model_base_url or DEFAULT_OLLAMA_URL
        return OllamaProvider(
            model_id,
            base_url=base,
            timeout_seconds=settings.provider_timeout_seconds,
            action_protocol=settings.action_protocol,
            temperature=settings.model_temperature,
            seed=settings.model_seed,
            thinking=settings.model_thinking,
        )
    if name == "halo":
        if not model_id or settings.halo_token_file is None:
            raise ConfigurationError(
                "VI_MODEL_ID and VI_HALO_TOKEN_FILE are required for the halo provider"
            )
        if settings.model_seed is not None or settings.model_thinking:
            raise ConfigurationError("HALO accepts neither a seed nor thinking")
        return HaloProvider(
            model_id,
            token_file=settings.halo_token_file,
            base_url=settings.model_base_url or DEFAULT_HALO_URL,
            timeout_seconds=settings.provider_timeout_seconds,
            temperature=settings.model_temperature,
        )
    raise ConfigurationError(f"unknown model provider: {name}")
