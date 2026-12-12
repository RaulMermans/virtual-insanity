"""Local JSONL trace sink. Storage failures are raised, never ignored."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from typing import Protocol

from virtual_insanity.core.contracts import RUN_ID_PATTERN
from virtual_insanity.core.errors import TraceStorageError
from virtual_insanity.observability.events import TraceEvent


class TraceSink(Protocol):
    def emit(self, event: TraceEvent) -> None: ...

    def path_for(self, run_id: str) -> Path: ...


def _resolved_dir(path: Path) -> Path:
    try:
        return path.resolve(strict=False)
    except OSError as exc:
        raise TraceStorageError(f"unable to resolve traces directory: {exc}") from exc


def _is_symlink(path: Path) -> bool:
    try:
        return stat.S_ISLNK(path.lstat().st_mode)
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise TraceStorageError(f"unable to inspect trace path: {exc}") from exc


class LocalJsonlSink:
    def __init__(self, traces_dir: Path, *, enabled: bool = True) -> None:
        self.traces_dir = traces_dir
        self.enabled = enabled
        if _is_symlink(traces_dir):
            raise TraceStorageError("refusing to use a symlink traces directory")
        self._root = _resolved_dir(traces_dir)

    def path_for(self, run_id: str) -> Path:
        if not RUN_ID_PATTERN.fullmatch(run_id):
            raise TraceStorageError("invalid run_id for trace storage")
        if "/" in run_id or "\\" in run_id or ".." in run_id:
            raise TraceStorageError("run_id must not contain path separators")
        candidate = Path(run_id)
        if candidate.is_absolute() or len(candidate.parts) != 1:
            raise TraceStorageError("run_id must be a single path segment")
        path = self._root / f"{run_id}.jsonl"
        if _is_symlink(path):
            raise TraceStorageError("refusing to write through a symlink trace file")
        parent = path.parent
        if _is_symlink(parent):
            raise TraceStorageError("refusing to write through a symlink traces directory")
        resolved = _resolved_dir(path)
        if not resolved.is_relative_to(self._root):
            raise TraceStorageError("trace path escapes the configured traces directory")
        return path

    def emit(self, event: TraceEvent) -> None:
        if not self.enabled:
            raise TraceStorageError(
                "trace sink is disabled; enable VI_TRACE_ENABLED to persist events"
            )
        try:
            if _is_symlink(self.traces_dir):
                raise TraceStorageError("refusing to use a symlink traces directory")
            self.traces_dir.mkdir(parents=True, exist_ok=True)
            root = _resolved_dir(self.traces_dir)
            if not root.is_relative_to(self._root) and root != self._root:
                raise TraceStorageError("traces directory changed to an unsafe location")
            self._root = root
            if hasattr(os, "chmod"):
                os.chmod(self.traces_dir, 0o700)
            path = self.path_for(event.run_id)
            if path.exists() and not path.is_file():
                raise TraceStorageError("trace path is not a regular file")
            if _is_symlink(path):
                raise TraceStorageError("refusing to write through a symlink trace file")
            line = json.dumps(event.sanitized_dump(), separators=(",", ":"))
            flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0)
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
        if not RUN_ID_PATTERN.fullmatch(run_id):
            raise TraceStorageError("invalid run_id for trace storage")
        return Path(f"memory://{run_id}.jsonl")

    def emit(self, event: TraceEvent) -> None:
        if not RUN_ID_PATTERN.fullmatch(event.run_id):
            raise TraceStorageError("invalid run_id for trace storage")
        self.events.append(event)


class FailingSink:
    def path_for(self, run_id: str) -> Path:
        return Path(f"fail://{run_id}.jsonl")

    def emit(self, event: TraceEvent) -> None:
        raise TraceStorageError("injected trace failure")
