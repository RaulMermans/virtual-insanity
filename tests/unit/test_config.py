from __future__ import annotations

import os

import pytest

from virtual_insanity.config import Settings, load_settings
from virtual_insanity.core.errors import ConfigurationError
from virtual_insanity.models.base import UnconfiguredModelProvider


def test_settings_load_from_isolated_env(isolated_runtime: object) -> None:
    settings = load_settings()
    assert settings.env.value == "test"
    assert settings.trace_enabled is True
    assert str(settings.resolved_data_dir()) == os.environ["VI_DATA_DIR"]
    assert os.environ["LANGCHAIN_TRACING_V2"] == "false"


def test_invalid_log_level_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VI_LOG_LEVEL", "LOUD")
    with pytest.raises(ConfigurationError):
        load_settings()


def test_credentials_in_base_url_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VI_MODEL_BASE_URL", "http://localhost?api_key=abc")
    with pytest.raises(ConfigurationError):
        load_settings()


def test_unconfigured_provider_has_no_live_inference() -> None:
    descriptor = UnconfiguredModelProvider(provider="ollama", model_id="llama").describe()
    assert descriptor.configured is True
    assert descriptor.live_inference_supported is False


def test_settings_defaults_do_not_require_model() -> None:
    settings = Settings()
    assert settings.model_provider is None
    assert settings.model_id is None
