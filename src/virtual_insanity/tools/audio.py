"""Local transcription with pinned faster-whisper weights. No implicit downloads."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from virtual_insanity.config import default_data_dir
from virtual_insanity.core.errors import ToolError
from virtual_insanity.tools.io import ToolContext
from virtual_insanity.tools.local_inference import INFERENCE_LOCK
from virtual_insanity.workspace import FORMAT_LIMITS, read_regular_file, resolve_file

MAX_SECONDS = 120
MAX_CHARS = 4_000
PINNED_MODEL_ID = "faster-whisper-small"
WEIGHTS_RELATIVE = Path("models") / "faster-whisper-small"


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
    duration_s: float | None = None
    note: str = (
        "this is a transcript only; it is not speaker identification, "
        "music recognition, or a verified answer"
    )
    untrusted: Literal[True] = True


def _weights_dir() -> Path:
    override = (os.environ.get("VI_AUDIO_WEIGHTS") or "").strip()
    if override:
        return Path(override)
    return default_data_dir() / WEIGHTS_RELATIVE


def _library_installed() -> bool:
    try:
        import faster_whisper  # type: ignore[import-untyped]  # noqa: F401
    except ImportError:
        return False
    return True


def _weights_present(path: Path) -> bool:
    return path.is_dir() and (path / "config.json").is_file()


def _weights_fingerprint(path: Path) -> str | None:
    if not path.is_dir():
        return None
    import hashlib

    digest = hashlib.sha256()
    for child in sorted(path.iterdir()):
        if child.is_file():
            digest.update(child.name.encode("utf-8"))
            digest.update(str(child.stat().st_size).encode("ascii"))
    return digest.hexdigest()


def audio_status() -> dict[str, object]:
    lib = _library_installed()
    weights = _weights_dir()
    cached = _weights_present(weights)
    ready = lib and cached
    reason = None
    if not lib:
        reason = "faster-whisper is not installed"
    elif not cached:
        reason = f"pinned weights missing at {weights}; download requires owner approval"
    return {
        "ready": ready,
        "engine": "faster-whisper" if lib else None,
        "model_id": PINNED_MODEL_ID if ready else None,
        "weights": str(weights),
        "weights_fingerprint": _weights_fingerprint(weights) if cached else None,
        "library": lib,
        "cached_weights": cached,
        "reason": reason,
        "candidate": "faster-whisper small INT8 CPU (~500MB, MIT); local_files_only",
    }


def _ffprobe_duration(path: str) -> float | None:
    binary = shutil.which("ffprobe") or str(Path.home() / ".local/bin/ffprobe")
    if not Path(binary).is_file():
        return None
    proc = subprocess.run(
        [
            binary,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            path,
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return None
    try:
        return float(proc.stdout.strip())
    except ValueError:
        return None


def audio_transcribe_handler(
    payload: BaseModel, context: ToolContext | None = None
) -> dict[str, Any]:
    data = AudioTranscribeInput.model_validate(payload.model_dump())
    status = audio_status()
    if not status.get("ready"):
        raise ToolError(
            str(status.get("reason") or "local transcription is unavailable"),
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
    duration = _ffprobe_duration(str(path))
    if duration is None:
        raise ToolError("audio duration could not be measured", code="capability_unavailable")
    if duration > data.max_seconds:
        raise ToolError("audio duration exceeds limit", code="workspace_limit")
    with INFERENCE_LOCK:
        segments, truncated = _faster_whisper(str(path), data.max_seconds)
    text = " ".join(str(item["text"]) for item in segments).strip()[:MAX_CHARS]
    return AudioTranscribeOutput(
        file_id=data.file_id,
        engine="faster-whisper",
        model_id=PINNED_MODEL_ID,
        segments=[TranscriptSegment.model_validate(item) for item in segments[:64]],
        text=text,
        truncated=truncated or len(text) >= MAX_CHARS,
        duration_s=duration,
    ).model_dump()


def _ffmpeg_wav(path: str) -> str:
    binary = shutil.which("ffmpeg") or str(Path.home() / ".local/bin/ffmpeg")
    if not Path(binary).is_file():
        raise ToolError("ffmpeg is required to decode audio", code="capability_unavailable")
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as handle:
        wav_name = handle.name
    proc = subprocess.run(
        [binary, "-y", "-i", path, "-ac", "1", "-ar", "16000", wav_name],
        check=False,
        capture_output=True,
        text=True,
    )
    wav = Path(wav_name)
    if proc.returncode != 0 or not wav.is_file() or wav.stat().st_size < 64:
        wav.unlink(missing_ok=True)
        raise ToolError("audio could not be decoded", code="tool_error")
    return str(wav)


def _faster_whisper(path: str, max_seconds: int) -> tuple[list[dict[str, object]], bool]:
    from faster_whisper import WhisperModel

    # shortcut: PyAV/faster-whisper decode is incompatible here; ffmpeg PCM is the stable path.
    wav = _ffmpeg_wav(path)
    try:
        weights = _weights_dir()
        model = WhisperModel(
            str(weights),
            device="cpu",
            compute_type="int8",
            local_files_only=True,
        )
        import numpy as np

        with wave.open(wav, "rb") as container:
            frames = container.readframes(container.getnframes())
            audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        parts, _info = model.transcribe(audio, beam_size=1, vad_filter=True)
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
        return segments, truncated
    finally:
        Path(wav).unlink(missing_ok=True)
