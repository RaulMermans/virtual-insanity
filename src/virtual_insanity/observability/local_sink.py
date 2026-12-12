"""Local JSONL trace sink. Storage failures are raised, never ignored."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Protocol

from virtual_insanity.core.errors import TraceStorageError
from virtual_insanity.observability.events import TraceEvent


class TraceSink(Protocol):
    def emit(self, event: TraceEvent) -> None: ...

    def path_for(self, run_id: str) -> Path: ...


class LocalJsonlSink:
    def __init__(self, traces_dir: Path, *, enabled: bool = True) -> None:
        self.traces_dir = traces_dir
        self.enabled = enabled

    def path_for(self, run_id: str) -> Path:
        return self.traces_dir / f"{run_id}.jsonl"

    def emit(self, event: TraceEvent) -> None:
        if not self.enabled:
            raise TraceStorageError(
                "trace sink is disabled; enable VI_TRACE_ENABLED to persist events"
            )
        try:
            self.traces_dir.mkdir(parents=True, exist_ok=True)
            if hasattr(os, "chmod"):
                os.chmod(self.traces_dir, 0o700)
            path = self.path_for(event.run_id)
            line = json.dumps(event.sanitized_dump(), separators=(",", ":"))
            flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND
            fd = os.open(path, flags, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as handle:
                handle.write(line + "\n")
                handle.flush()
            if hasattr(os, "chmod"):
                os.chmod(path, 0o600)
        except TraceStorageError:
            raise
        except OSError as exc:
            raise TraceStorageError(f"failed to persist trace event: {exc}") from exc


class MemorySink:
    """In-memory sink for isolated graph tests."""

    def __init__(self) -> None:
        self.events: list[TraceEvent] = []

    def path_for(self, run_id: str) -> Path:
        return Path(f"memory://{run_id}.jsonl")

    def emit(self, event: TraceEvent) -> None:
        self.events.append(event)


class FailingSink:
    def path_for(self, run_id: str) -> Path:
        return Path(f"fail://{run_id}.jsonl")

    def emit(self, event: TraceEvent) -> None:
        raise TraceStorageError("injected trace failure")
