from __future__ import annotations

from virtual_insanity.core.agent import initialize
from virtual_insanity.core.state import GraphState
from virtual_insanity.models.scripted import ScriptedProvider
from virtual_insanity.observability.local_sink import MemorySink


def test_initialize_preserves_intake_deadline() -> None:
    sink = MemorySink()
    state: GraphState = {
        "run_id": "deadln01",
        "timeout_seconds": 30.0,
        "deadline_monotonic": 123.0,
        "objective": "x",
        "max_steps": 4,
        "max_model_calls": 4,
        "max_tool_calls": 4,
        "max_tokens": 100,
    }
    updated = initialize(
        state,
        {"configurable": {"trace_sink": sink, "provider": ScriptedProvider([]), "policy": None}},
    )
    assert "deadline_monotonic" not in updated
    merged = {**state, **updated}
    assert merged["deadline_monotonic"] == 123.0
