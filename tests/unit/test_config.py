from __future__ import annotations

import os
from pathlib import Path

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
    assert settings.action_protocol == "json_v2"
    assert settings.experimental_working_state is False
    assert settings.execution_strategy == "react"
    assert settings.experimental_conversation_continuity is False
    assert settings.experimental_progress_recovery is False


def test_blank_optional_env_normalized(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VI_DATA_DIR", "  ")
    monkeypatch.setenv("VI_MODEL_PROVIDER", "")
    monkeypatch.setenv("VI_MODEL_ID", "")
    monkeypatch.setenv("VI_MODEL_BASE_URL", "")
    monkeypatch.setenv("VI_POLICY_PATH", "")
    settings = load_settings()
    assert settings.data_dir is None
    assert settings.model_provider is None
    assert settings.model_id is None
    assert settings.model_base_url is None
    assert settings.policy_path is None
    assert settings.allow_cloud_inference is False


def test_policy_path_setting_is_used(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from virtual_insanity.execution.policy import load_policy

    policy_file = tmp_path / "custom.yaml"
    policy_file.write_text(
        "version: 1\ndefault_authority: read_only\nallow_external_side_effects: false\n"
        "allow_non_dry_run: false\nsupported_modalities: []\nsupported_tools: []\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("VI_POLICY_PATH", str(policy_file))
    settings = load_settings()
    policy = load_policy(settings.resolved_policy_path())
    assert policy.allow_non_dry_run is False


def test_env_example_does_not_set_repo_data_dir() -> None:
    text = Path(__file__).resolve().parents[2] / ".env.example"
    active = [
        line.strip()
        for line in text.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert not any(line.startswith("VI_DATA_DIR=") for line in active)
