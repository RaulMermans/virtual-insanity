"""Deployment settings. Distinct from versioned policies and per-run parameters."""

from __future__ import annotations

import os
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from virtual_insanity.core.errors import ConfigurationError
from virtual_insanity.paths import default_policy_path
from virtual_insanity.privacy import apply_external_telemetry_restrictions


class RuntimeEnvironment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


def default_data_dir() -> Path:
    """Platform-local data directory outside the repository."""

    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        return base / "virtual-insanity"
    if sys_platform() == "darwin":
        return Path.home() / "Library" / "Application Support" / "virtual-insanity"
    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg:
        return Path(xdg) / "virtual-insanity"
    return Path.home() / ".local" / "share" / "virtual-insanity"


def sys_platform() -> str:
    import sys

    return sys.platform


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="VI_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: RuntimeEnvironment = RuntimeEnvironment.DEVELOPMENT
    data_dir: Path | None = None
    log_level: str = "INFO"
    trace_enabled: bool = True
    model_provider: str | None = None
    model_id: str | None = None
    model_base_url: str | None = None
    halo_token_file: Path | None = None
    policy_path: Path | None = None
    provider_timeout_seconds: float = Field(default=30.0, gt=0, le=300.0)
    allow_cloud_inference: bool = False
    action_protocol: Literal["json_v1", "json_v2", "ollama_tools"] = "json_v2"
    model_temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    model_seed: int | None = Field(default=None, ge=0)
    model_thinking: bool | None = None
    experimental_working_state: bool = False
    execution_strategy: Literal["react", "plan_execute"] = "react"
    experimental_conversation_continuity: bool = False
    experimental_progress_recovery: bool = False
    search_provider: Literal["wikipedia", "mediawiki", "searxng", "brave"] = "wikipedia"
    max_workspace_files: int = Field(default=32, ge=1, le=256)
    max_file_bytes: int = Field(default=20_000_000, ge=1)
    max_workspace_bytes: int = Field(default=32_000_000, ge=1)
    max_artifact_count: int = Field(default=8, ge=1, le=64)
    max_output_bytes: int = Field(default=1_000_000, ge=1)

    @field_validator(
        "data_dir",
        "model_provider",
        "model_id",
        "model_base_url",
        "halo_token_file",
        "policy_path",
        mode="before",
    )
    @classmethod
    def blank_optional_to_none(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR"}
        upper = value.upper()
        if upper not in allowed:
            raise ValueError(f"log_level must be one of {sorted(allowed)}")
        return upper

    @field_validator("model_base_url")
    @classmethod
    def reject_placeholder_secrets(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if any(token in value.lower() for token in ("api_key", "password", "secret=")):
            raise ValueError("model_base_url must not contain credentials")
        return value

    def resolved_data_dir(self) -> Path:
        return self.data_dir if self.data_dir is not None else default_data_dir()

    def traces_dir(self) -> Path:
        return self.resolved_data_dir() / "traces"

    def resolved_policy_path(self) -> Path:
        return self.policy_path if self.policy_path is not None else default_policy_path()

    def workspace_limits(self) -> dict[str, int]:
        return {
            "max_file_count": self.max_workspace_files,
            "max_file_bytes": self.max_file_bytes,
            "max_workspace_bytes": self.max_workspace_bytes,
            "max_artifact_count": self.max_artifact_count,
            "max_output_bytes": self.max_output_bytes,
        }

    def apply_privacy_defaults(self) -> None:
        apply_external_telemetry_restrictions()


def load_settings() -> Settings:
    try:
        settings = Settings()
    except Exception as exc:
        raise ConfigurationError(f"invalid configuration: {exc}") from exc
    settings.apply_privacy_defaults()
    return settings
