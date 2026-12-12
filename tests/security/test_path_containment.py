from __future__ import annotations

from pathlib import Path

import pytest

from virtual_insanity.core.errors import TraceStorageError
from virtual_insanity.observability.events import EventType, TraceEvent
from virtual_insanity.observability.local_sink import LocalJsonlSink, MemorySink


def test_invalid_run_id_rejected_at_sink(tmp_path: Path) -> None:
    sink = LocalJsonlSink(tmp_path / "traces")
    with pytest.raises(TraceStorageError, match="invalid run_id"):
        sink.emit(
            TraceEvent(
                run_id="../etc/passwd",
                event_type=EventType.MISSION_STARTED,
                status="started",
            )
        )


def test_memory_sink_validates_run_id() -> None:
    sink = MemorySink()
    with pytest.raises(TraceStorageError, match="invalid run_id"):
        sink.emit(TraceEvent(run_id="..", event_type=EventType.MISSION_STARTED, status="started"))


def test_symlink_escape_rejected(tmp_path: Path) -> None:
    traces = tmp_path / "traces"
    traces.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    target = outside / "stolen.jsonl"
    target.write_text("nope\n", encoding="utf-8")
    link = traces / "abcdefgh.jsonl"
    link.symlink_to(target)
    sink = LocalJsonlSink(traces)
    with pytest.raises(TraceStorageError):
        sink.emit(
            TraceEvent(run_id="abcdefgh", event_type=EventType.MISSION_STARTED, status="started")
        )
    assert target.read_text(encoding="utf-8") == "nope\n"
