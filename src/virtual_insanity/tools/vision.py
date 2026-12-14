"""Local visual questions. Specialized models observe; they do not authorize."""

from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from virtual_insanity.core.errors import ToolError
from virtual_insanity.tools.io import ToolContext
from virtual_insanity.tools.local_inference import INFERENCE_LOCK
from virtual_insanity.workspace import FORMAT_LIMITS, read_regular_file, resolve_file

VISION_FAMILIES = (
    "llava",
    "bakllava",
    "moondream",
    "minicpm-v",
    "qwen2-vl",
    "qwen2.5-vl",
    "llama3.2-vision",
    "gemma3",
)
CODER_BLOCKLIST = ("qwen3-coder",)
MAX_QUESTION = 512
MAX_OBSERVATION = 2_000


class ImageAskInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str = Field(min_length=1, max_length=32)
    question: str = Field(min_length=3, max_length=MAX_QUESTION)


class ImageAskOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str
    model_id: str
    question: str
    observation: str
    untrusted: Literal[True] = True
    note: str = "visual observation is not a verified mission success"


def vision_status() -> dict[str, object]:
    configured = (os.environ.get("VI_VISION_MODEL") or "").strip()
    tags = _ollama_names()
    if configured and any(part in configured.lower() for part in CODER_BLOCKLIST):
        configured = ""
    candidate = configured if configured in tags else _pick_vision_model(tags)
    present = bool(candidate) and candidate in tags
    return {
        "ready": present,
        "model_id": candidate if present else None,
        "reason": None
        if present
        else "no local vision model; candidate download requires owner approval",
        "candidate": "llava:7b (approx 4GiB, Apache-2.0/community weights; needs GPU or slow CPU)",
    }


def _ollama_names() -> set[str]:
    url = (os.environ.get("VI_MODEL_BASE_URL") or "http://127.0.0.1:11434").rstrip("/")
    try:
        with urllib.request.urlopen(f"{url}/api/tags", timeout=2) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (OSError, urllib.error.URLError, json.JSONDecodeError, TimeoutError):
        return set()
    names: set[str] = set()
    for item in payload.get("models") or []:
        if isinstance(item, dict) and item.get("name"):
            names.add(str(item["name"]))
    return names


def _pick_vision_model(names: set[str]) -> str:
    configured = (os.environ.get("VI_VISION_MODEL") or "").strip()
    if configured and configured in names:
        if any(part in configured.lower() for part in CODER_BLOCKLIST):
            return ""
        return configured
    for name in sorted(names):
        lower = name.lower()
        if any(part in lower for part in CODER_BLOCKLIST):
            continue
        if any(family in lower for family in VISION_FAMILIES):
            return name
    return ""


def image_ask_handler(payload: BaseModel, context: ToolContext | None = None) -> dict[str, Any]:
    data = ImageAskInput.model_validate(payload.model_dump())
    status = vision_status()
    model_id = status.get("model_id")
    if not status.get("ready") or not isinstance(model_id, str) or not model_id:
        raise ToolError(
            "local vision model is unavailable; image ingestion is not image understanding",
            code="capability_unavailable",
        )
    if context is None or context.workspace is None:
        raise ToolError("workspace is required", code="workspace_error")
    record = context.workspace.files.get(data.file_id)
    if record is None:
        raise ToolError("unknown file id", code="workspace_path_rejected")
    suffix = str(record.name).lower()
    if not suffix.endswith(".png"):
        raise ToolError("image_ask accepts png workspace files", code="tool_error")
    path = resolve_file(context.workspace, data.file_id)
    blob = read_regular_file(path, max_bytes=FORMAT_LIMITS[".png"])
    encoded = base64.b64encode(blob).decode("ascii")
    url = (os.environ.get("VI_MODEL_BASE_URL") or "http://127.0.0.1:11434").rstrip("/")
    body = json.dumps(
        {
            "model": model_id,
            "prompt": data.question,
            "images": [encoded],
            "stream": False,
            "options": {"temperature": 0},
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        f"{url}/api/generate",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with INFERENCE_LOCK:
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                payload_out = json.loads(response.read().decode("utf-8"))
        except (OSError, urllib.error.URLError, json.JSONDecodeError, TimeoutError) as exc:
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
        question=data.question,
        observation=observation,
    ).model_dump()
