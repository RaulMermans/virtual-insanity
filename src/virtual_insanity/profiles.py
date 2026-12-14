"""Named execution profiles. Defaults stay programmatic-only."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from virtual_insanity.core.errors import ConfigurationError

QUALIFIED_PROFILE_ID = "qualified-react"
QUALIFIED_MODEL = "qwen3-coder:30b"
QUALIFIED_DIGEST = "06c1097efce0431c2045fe7b2e5108366e43bee1b4603a7aded8f21689e90bca"
QUALIFIED_PROTOCOL = "ollama_tools"


class ExecutionProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    description: str = ""
    model: str
    digest: str
    protocol: Literal["json_v1", "json_v2", "ollama_tools"]
    execution_strategy: Literal["react", "plan_execute"] = "react"
    conversation_continuity: bool = False
    progress_recovery: bool = False
    working_state: bool = False
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    enable_research: bool = False
    enable_browser: bool = False


def default_profile_path() -> Path:
    return Path(__file__).resolve().parents[2] / "evals" / "profiles" / "qualified-react.json"


def load_execution_profile(path: Path | None = None) -> ExecutionProfile:
    target = path if path is not None else default_profile_path()
    try:
        raw: Any = json.loads(target.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ConfigurationError(f"unable to read execution profile: {exc}") from exc
    try:
        return ExecutionProfile.model_validate(raw)
    except Exception as exc:
        raise ConfigurationError(f"invalid execution profile: {exc}") from exc


def apply_profile_env(profile: ExecutionProfile) -> dict[str, str]:
    """Environment overlays. Does not enable research or browser by itself."""

    return {
        "VI_EXECUTION_STRATEGY": profile.execution_strategy,
        "VI_ACTION_PROTOCOL": profile.protocol,
        "VI_EXPERIMENTAL_WORKING_STATE": "true" if profile.working_state else "false",
        "VI_EXPERIMENTAL_CONVERSATION_CONTINUITY": (
            "true" if profile.conversation_continuity else "false"
        ),
        "VI_EXPERIMENTAL_PROGRESS_RECOVERY": "true" if profile.progress_recovery else "false",
        "VI_MODEL_TEMPERATURE": str(profile.temperature),
    }
