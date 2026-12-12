from __future__ import annotations

import json
import os
import socket
from pathlib import Path

import pytest

from virtual_insanity.config import load_settings
from virtual_insanity.core.contracts import MissionRequest
from virtual_insanity.core.graph import run_mission
from virtual_insanity.observability.events import EventType, TraceEvent
from virtual_insanity.observability.local_sink import LocalJsonlSink, MemorySink


def test_objective_absent_from_default_traces() -> None:
    sink = MemorySink()
    objective = "SECRET_OBJECTIVE_DO_NOT_TRACE"
    run_mission(MissionRequest(objective=objective, dry_run=True), sink)
    serialized = json.dumps([event.sanitized_dump() for event in sink.events])
    assert "SECRET_OBJECTIVE_DO_NOT_TRACE" not in serialized


def test_secrets_not_serialized_on_events() -> None:
    event = TraceEvent(run_id="abcdefgh", event_type=EventType.MISSION_STARTED, status="started")
    dumped = event.sanitized_dump()
    assert "api_key" not in dumped
    assert "password" not in dumped
    assert "prompt" not in dumped


def test_gitignore_excludes_runtime_files() -> None:
    gitignore = Path(__file__).resolve().parents[2] / ".gitignore"
    text = gitignore.read_text(encoding="utf-8")
    for token in (".env", "traces/", "checkpoints/", "*.jsonl"):
        assert token in text


def test_no_outbound_sockets_during_smoke(monkeypatch: pytest.MonkeyPatch) -> None:
    def blocked(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("network access is not allowed during smoke execution")

    monkeypatch.setattr(socket.socket, "__init__", blocked)
    sink = MemorySink()
    result = run_mission(MissionRequest(objective="Hello World", dry_run=True), sink)
    assert result.error is None


def test_external_tracing_disabled() -> None:
    load_settings()
    assert os.environ.get("LANGCHAIN_TRACING_V2", "").lower() == "false"
    assert os.environ.get("LANGSMITH_TRACING", "").lower() == "false"
    assert os.environ.get("LANGGRAPH_STRICT_MSGPACK") == "true"
    assert "LANGCHAIN_API_KEY" not in os.environ


def test_privacy_applied_without_load_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "true")
    monkeypatch.setenv("LANGCHAIN_API_KEY", "sk-test")
    from virtual_insanity.core.contracts import MissionRequest
    from virtual_insanity.core.graph import run_mission
    from virtual_insanity.observability.local_sink import MemorySink

    run_mission(MissionRequest(objective="Hello World", dry_run=True), MemorySink())
    assert os.environ.get("LANGCHAIN_TRACING_V2") == "false"
    assert "LANGCHAIN_API_KEY" not in os.environ


def test_isolated_data_dir(isolated_runtime: Path) -> None:
    settings = load_settings()
    assert settings.resolved_data_dir() == isolated_runtime
    sink = LocalJsonlSink(settings.traces_dir())
    result = run_mission(MissionRequest(objective="Hello World", dry_run=True), sink)
    assert sink.path_for(result.run_id).is_relative_to(isolated_runtime)
