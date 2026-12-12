from __future__ import annotations

import pytest
from langgraph.graph.state import CompiledStateGraph

from virtual_insanity.core.contracts import MissionRequest, TerminalStatus
from virtual_insanity.core.errors import TraceStorageError
from virtual_insanity.core.graph import compile_graph, run_mission
from virtual_insanity.observability.events import EventType
from virtual_insanity.observability.local_sink import FailingSink, MemorySink


def test_graph_compiles() -> None:
    compiled = compile_graph()
    assert isinstance(compiled, CompiledStateGraph)


def test_dry_run_executes_compiled_graph() -> None:
    sink = MemorySink()
    result = run_mission(MissionRequest(objective="Hello World", dry_run=True), sink)
    assert result.status == TerminalStatus.DRY_RUN_COMPLETED
    assert result.dry_run is True
    assert result.steps_executed == 1
    assert result.output["side_effects"] is False
    assert result.error is None


def test_state_initializes_unique_run() -> None:
    sink = MemorySink()
    request = MissionRequest(objective="Hello World", dry_run=True, run_id="testrun01")
    result = run_mission(request, sink)
    assert result.run_id == "testrun01"
    assert all(event.run_id == "testrun01" for event in sink.events)


def test_lifecycle_event_order() -> None:
    sink = MemorySink()
    run_mission(MissionRequest(objective="Hello World", dry_run=True), sink)
    types = [event.event_type for event in sink.events]
    assert types[0] == EventType.MISSION_STARTED
    assert types[1] == EventType.MISSION_VALIDATED
    assert EventType.GRAPH_STARTED in types
    assert types[-1] == EventType.MISSION_COMPLETED
    assert types.index(EventType.GRAPH_STARTED) < types.index(EventType.MISSION_COMPLETED)


def test_non_dry_run_blocked() -> None:
    sink = MemorySink()
    result = run_mission(MissionRequest(objective="Hello World", dry_run=False), sink)
    assert result.status == TerminalStatus.BLOCKED
    assert result.error is not None
    assert result.error.code == "live_execution_blocked"


def test_trace_failure_is_surfaced() -> None:
    with pytest.raises(TraceStorageError, match="injected"):
        run_mission(MissionRequest(objective="Hello World", dry_run=True), FailingSink())


def test_execution_is_bounded_by_max_steps() -> None:
    sink = MemorySink()
    result = run_mission(MissionRequest(objective="Hello World", dry_run=True, max_steps=1), sink)
    assert result.steps_executed <= 1
