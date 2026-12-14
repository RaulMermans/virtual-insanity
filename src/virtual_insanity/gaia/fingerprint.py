"""Immutable GAIA run configuration fingerprint."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

from virtual_insanity.gaia.attachments import attachment_source
from virtual_insanity.models.base import ModelProviderDescriptor
from virtual_insanity.models.ollama import PROMPT_VERSION
from virtual_insanity.profiles import ExecutionProfile
from virtual_insanity.research.gateway import search_provider_status
from virtual_insanity.tools.audio import audio_status
from virtual_insanity.tools.registry import TOOL_CAPABILITY_VERSIONS
from virtual_insanity.tools.vision import vision_status

TASK_SET_ID = "hf-agents-course-unit4"
FROZEN_BUDGETS = {
    "max_steps": 16,
    "max_model_calls": 16,
    "max_tool_calls": 16,
    "timeout_seconds": 240.0,
    "max_tokens": 100_000,
    "max_http_requests": 24,
}


def git_revision() -> str | None:
    repo = Path(__file__).resolve().parents[3]
    proc = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        check=False,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return None
    return proc.stdout.strip() or None


def git_execution_identity() -> dict[str, object]:
    repo = Path(__file__).resolve().parents[3]
    head = git_revision()
    dirty_proc = subprocess.run(
        ["git", "-C", str(repo), "status", "--porcelain"],
        check=False,
        capture_output=True,
        text=True,
    )
    dirty = bool(dirty_proc.stdout.strip()) if dirty_proc.returncode == 0 else True
    return {
        "head": head,
        "dirty": dirty,
        "execution_matches_head": bool(head) and not dirty,
    }


def configuration_payload(
    profile: ExecutionProfile,
    identity: ModelProviderDescriptor,
    *,
    search_status: dict[str, object] | None = None,
) -> dict[str, Any]:
    vision = vision_status()
    audio = audio_status()
    search = search_status if search_status is not None else search_provider_status()
    return {
        "primary_model": identity.model_id,
        "digest": identity.digest,
        "specialized_models": {
            "vision": {
                "model_id": vision.get("model_id"),
                "digest": vision.get("digest"),
                "ready": vision.get("ready"),
            },
            "audio": {
                "engine": audio.get("engine"),
                "model_id": audio.get("model_id"),
                "ready": audio.get("ready"),
                "weights": audio.get("weights"),
                "weights_fingerprint": audio.get("weights_fingerprint"),
            },
        },
        "protocol": profile.protocol,
        "prompt_version": PROMPT_VERSION,
        "execution_profile": profile.id,
        "execution_strategy": profile.execution_strategy,
        "search_provider": search,
        "tool_capability_versions": TOOL_CAPABILITY_VERSIONS,
        "sampling": {"temperature": profile.temperature},
        "budgets": FROZEN_BUDGETS,
        "task_set": TASK_SET_ID,
        "conversation_continuity": profile.conversation_continuity,
        "progress_recovery": profile.progress_recovery,
        "working_state": profile.working_state,
        "code_snapshot": git_execution_identity(),
        "attachment_source": attachment_source(),
    }


def fingerprint_hex(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
