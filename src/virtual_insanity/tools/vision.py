"""Local visual questions over loopback Ollama. Specialized models observe only."""

from __future__ import annotations

import base64
import io
import os
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from virtual_insanity.core.errors import ProviderError, ToolError
from virtual_insanity.models.ollama import (
    DEFAULT_OLLAMA_URL,
    is_local_base_url,
    ollama_json,
)
from virtual_insanity.tools.io import ToolContext
from virtual_insanity.tools.local_inference import INFERENCE_LOCK
from virtual_insanity.workspace import FORMAT_LIMITS, read_regular_file, resolve_file

APPROVED_VISION_MODELS = frozenset({"qwen2.5vl:7b"})
CODER_BLOCKLIST = ("qwen3-coder",)
MAX_QUESTION = 512
MAX_OBSERVATION = 2_000
MAX_PIXELS = 4_000_000
MAX_EDGE = 2048


class ImageAskInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str = Field(min_length=1, max_length=32)
    question: str = Field(min_length=3, max_length=MAX_QUESTION)


class ImageAskOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str
    model_id: str
    digest: str | None = None
    question: str
    observation: str
    untrusted: Literal[True] = True
    note: str = "visual observation is not a verified mission success"


def _configured_model() -> str:
    return (os.environ.get("VI_VISION_MODEL") or "").strip()


def _show_is_vision(name: str) -> tuple[bool, str | None]:
    try:
        payload = ollama_json("/api/show", {"name": name}, timeout=5.0)
    except ProviderError:
        return False, None
    caps = payload.get("capabilities")
    families = payload.get("details", {}) if isinstance(payload.get("details"), dict) else {}
    family_list = families.get("families") or families.get("family")
    blob = " ".join(
        str(item)
        for item in (
            caps if isinstance(caps, list) else [],
            family_list if isinstance(family_list, list) else [family_list],
            payload.get("model"),
        )
        if item
    ).lower()
    vision = False
    if isinstance(caps, list) and "vision" in {str(item).lower() for item in caps}:
        vision = True
    if "vl" in name.lower() or "vision" in blob:
        vision = True
    return vision, None


def _listed() -> dict[str, str | None]:
    try:
        payload = ollama_json("/api/tags", None, timeout=2.0)
    except ProviderError:
        return {}
    names: dict[str, str | None] = {}
    for item in payload.get("models") or []:
        if isinstance(item, dict) and isinstance(item.get("name"), str):
            digest = item.get("digest")
            names[str(item["name"])] = digest if isinstance(digest, str) else None
    return names


def vision_status() -> dict[str, object]:
    configured = _configured_model()
    if any(part in configured.lower() for part in CODER_BLOCKLIST):
        return {
            "ready": False,
            "model_id": None,
            "digest": None,
            "reason": "coder models are not vision models",
            "candidate": "qwen2.5vl:7b (~6GiB, Apache-2.0 Qwen weights; local Ollama only)",
        }
    listed = _listed()
    if not configured:
        return {
            "ready": False,
            "model_id": None,
            "digest": None,
            "reason": "VI_VISION_MODEL is unset; approved candidate is qwen2.5vl:7b",
            "candidate": "qwen2.5vl:7b (~6GiB, Apache-2.0 Qwen weights; local Ollama only)",
        }
    if configured not in APPROVED_VISION_MODELS:
        return {
            "ready": False,
            "model_id": None,
            "digest": None,
            "reason": f"{configured} is not an approved vision model",
            "candidate": "qwen2.5vl:7b (~6GiB, Apache-2.0 Qwen weights; local Ollama only)",
        }
    if configured not in listed:
        return {
            "ready": False,
            "model_id": configured,
            "digest": None,
            "reason": "approved vision model is not installed locally",
            "candidate": "qwen2.5vl:7b (~6GiB, Apache-2.0 Qwen weights; local Ollama only)",
        }
    is_vision, _ = _show_is_vision(configured)
    if not is_vision:
        return {
            "ready": False,
            "model_id": configured,
            "digest": listed.get(configured),
            "reason": "local model did not advertise vision capability",
            "candidate": "qwen2.5vl:7b (~6GiB, Apache-2.0 Qwen weights; local Ollama only)",
        }
    return {
        "ready": True,
        "model_id": configured,
        "digest": listed.get(configured),
        "reason": None,
        "candidate": None,
    }


def image_ask_handler(payload: BaseModel, context: ToolContext | None = None) -> dict[str, Any]:
    data = ImageAskInput.model_validate(payload.model_dump())
    if not is_local_base_url(os.environ.get("VI_MODEL_BASE_URL") or DEFAULT_OLLAMA_URL):
        raise ToolError("vision inference is loopback-only", code="network_blocked")
    status = vision_status()
    model_id = status.get("model_id")
    if not status.get("ready") or not isinstance(model_id, str) or not model_id:
        raise ToolError(
            str(status.get("reason") or "local vision model is unavailable"),
            code="capability_unavailable",
        )
    if context is None or context.workspace is None:
        raise ToolError("workspace is required", code="workspace_error")
    record = context.workspace.files.get(data.file_id)
    if record is None:
        raise ToolError("unknown file id", code="workspace_path_rejected")
    if not str(record.name).lower().endswith(".png"):
        raise ToolError("image_ask accepts png workspace files", code="tool_error")
    path = resolve_file(context.workspace, data.file_id)
    blob = read_regular_file(path, max_bytes=FORMAT_LIMITS[".png"])
    try:
        from PIL import Image
    except ImportError as exc:
        raise ToolError("pillow is required to bound image decoding", code="tool_error") from exc
    try:
        image = Image.open(io.BytesIO(blob))
        image.load()
    except Exception as exc:
        raise ToolError("png could not be decoded", code="tool_error") from exc
    width, height = image.size
    if width > MAX_EDGE or height > MAX_EDGE or width * height > MAX_PIXELS:
        raise ToolError("image exceeds dimension limits", code="workspace_limit")
    encoded = base64.b64encode(blob).decode("ascii")
    with INFERENCE_LOCK:
        try:
            payload_out = ollama_json(
                "/api/generate",
                {
                    "model": model_id,
                    "prompt": data.question,
                    "images": [encoded],
                    "stream": False,
                    "options": {"temperature": 0, "num_predict": 128},
                },
                timeout=120.0,
            )
        except ProviderError as exc:
            raise ToolError("vision inference failed", code="specialized_inference_failed") from exc
    observation = str(payload_out.get("response") or "").strip()[:MAX_OBSERVATION]
    if not observation:
        raise ToolError(
            "vision model returned an empty observation",
            code="specialized_inference_failed",
        )
    return ImageAskOutput(
        file_id=data.file_id,
        model_id=model_id,
        digest=str(status.get("digest")) if status.get("digest") else None,
        question=data.question,
        observation=observation,
    ).model_dump()
