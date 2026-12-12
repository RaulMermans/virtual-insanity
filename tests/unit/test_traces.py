from __future__ import annotations

import json
import stat
from pathlib import Path

import pytest

from virtual_insanity.core.errors import TraceStorageError
from virtual_insanity.observability.events import EventType, TraceEvent
from virtual_insanity.observability.local_sink import LocalJsonlSink


def test_trace_schema_roundtrip() -> None:
    event = TraceEvent(run_id="abcdefgh", event_type=EventType.NODE_COMPLETED, status="completed")
    dumped = event.sanitized_dump()
    assert dumped["schema_version"] == "1"
    assert "objective" not in dumped
    restored = TraceEvent.model_validate(dumped)
    assert restored.run_id == "abcdefgh"


def test_local_sink_persists_jsonl(tmp_path: Path) -> None:
    sink = LocalJsonlSink(tmp_path / "traces")
    event = TraceEvent(run_id="run-0001", event_type=EventType.MISSION_STARTED, status="started")
    sink.emit(event)
    path = sink.path_for("run-0001")
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    payload = json.loads(lines[0])
    assert payload["run_id"] == "run-0001"
    mode = path.stat().st_mode
    assert stat.S_IMODE(mode) == 0o600


def test_disabled_sink_fails_explicitly(tmp_path: Path) -> None:
    sink = LocalJsonlSink(tmp_path / "traces", enabled=False)
    event = TraceEvent(run_id="run-0002", event_type=EventType.MISSION_STARTED, status="started")
    with pytest.raises(TraceStorageError):
        sink.emit(event)
