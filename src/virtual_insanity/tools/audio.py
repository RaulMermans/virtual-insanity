"""Local transcription. Not speaker ID, music recognition, or general audio QA."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from virtual_insanity.core.errors import ToolError
from virtual_insanity.tools.io import ToolContext
from virtual_insanity.tools.local_inference import INFERENCE_LOCK
from virtual_insanity.workspace import FORMAT_LIMITS, read_regular_file, resolve_file

MAX_SECONDS = 120
MAX_CHARS = 4_000


class AudioTranscribeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str = Field(min_length=1, max_length=32)
    max_seconds: int = Field(default=60, ge=1, le=MAX_SECONDS)


class TranscriptSegment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: float | None = None
    end: float | None = None
    text: str


class AudioTranscribeOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str
    engine: str
    model_id: str | None
    segments: list[TranscriptSegment]
    text: str
    truncated: bool
    note: str = (
        "this is a transcript only; it is not speaker identification, "
        "music recognition, or a verified answer"
    )
    untrusted: Literal[True] = True


def audio_status() -> dict[str, object]:
    try:
        import faster_whisper  # type: ignore[import-not-found]  # noqa: F401
    except ImportError:
        try:
            import whisper  # type: ignore[import-not-found]  # noqa: F401
        except ImportError:
            return {
                "ready": False,
                "engine": None,
                "reason": "no local speech engine installed",
                "candidate": (
                    "faster-whisper small (~500MB weights, MIT; CPU possible, GPU preferred). "
                    "Download requires owner approval."
                ),
            }
        return {"ready": True, "engine": "whisper", "reason": None, "candidate": None}
    return {"ready": True, "engine": "faster-whisper", "reason": None, "candidate": None}


def audio_transcribe_handler(
    payload: BaseModel, context: ToolContext | None = None
) -> dict[str, Any]:
    data = AudioTranscribeInput.model_validate(payload.model_dump())
    status = audio_status()
    if not status.get("ready"):
        raise ToolError(
            "local transcription is unavailable; ingestion is not understanding",
            code="capability_unavailable",
        )
    if context is None or context.workspace is None:
        raise ToolError("workspace is required", code="workspace_error")
    record = context.workspace.files.get(data.file_id)
    if record is None:
        raise ToolError("unknown file id", code="workspace_path_rejected")
    if not str(record.name).lower().endswith(".mp3"):
        raise ToolError("audio_transcribe accepts mp3 workspace files", code="tool_error")
    path = resolve_file(context.workspace, data.file_id)
    read_regular_file(path, max_bytes=FORMAT_LIMITS[".mp3"])
    engine = str(status.get("engine"))
    with INFERENCE_LOCK:
        if engine == "faster-whisper":
            segments, model_id, truncated = _faster_whisper(str(path), data.max_seconds)
        else:
            segments, model_id, truncated = _openai_whisper(str(path), data.max_seconds)
    text = " ".join(str(item["text"]) for item in segments).strip()[:MAX_CHARS]
    return AudioTranscribeOutput(
        file_id=data.file_id,
        engine=engine,
        model_id=model_id,
        segments=[TranscriptSegment.model_validate(item) for item in segments[:64]],
        text=text,
        truncated=truncated or len(text) >= MAX_CHARS,
    ).model_dump()


def _faster_whisper(path: str, max_seconds: int) -> tuple[list[dict[str, object]], str, bool]:
    from faster_whisper import WhisperModel

    model = WhisperModel("tiny", device="cpu", compute_type="int8")
    parts, info = model.transcribe(path, beam_size=1)
    segments: list[dict[str, object]] = []
    truncated = False
    for item in parts:
        if item.start is not None and item.start > max_seconds:
            truncated = True
            break
        segments.append(
            {"start": item.start, "end": item.end, "text": (item.text or "").strip()[:500]}
        )
        if len(segments) >= 64:
            truncated = True
            break
    return segments, f"faster-whisper:{getattr(info, 'language', 'tiny')}", truncated


def _openai_whisper(path: str, max_seconds: int) -> tuple[list[dict[str, object]], str, bool]:
    import whisper

    model = whisper.load_model("tiny")
    result = model.transcribe(path)
    segments: list[dict[str, object]] = []
    truncated = False
    for item in result.get("segments") or []:
        start = float(item.get("start") or 0)
        if start > max_seconds:
            truncated = True
            break
        segments.append(
            {
                "start": start,
                "end": item.get("end"),
                "text": str(item.get("text") or "").strip()[:500],
            }
        )
    return segments, "whisper:tiny", truncated
