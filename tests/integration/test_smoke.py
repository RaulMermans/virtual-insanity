from __future__ import annotations

import json
from pathlib import Path

from virtual_insanity.config import load_settings
from virtual_insanity.core.contracts import MissionRequest, TerminalStatus
from virtual_insanity.core.graph import run_mission
from virtual_insanity.observability.local_sink import LocalJsonlSink


def test_smoke_persists_correlated_traces(isolated_runtime: Path) -> None:
    settings = load_settings()
    sink = LocalJsonlSink(settings.traces_dir())
    request = MissionRequest(objective="Hello World", dry_run=True)
    result = run_mission(request, sink)
    assert result.status == TerminalStatus.DRY_RUN_COMPLETED
    path = sink.path_for(result.run_id)
    assert path.is_file()
    events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert events[0]["run_id"] == result.run_id
    types = [event["event_type"] for event in events]
    assert types[0] == "mission.started"
    assert types[-1] == "mission.completed"


def test_eval_fixture_objectives_are_dry_run_safe() -> None:
    fixture = Path(__file__).resolve().parents[2] / "evals" / "cases" / "smoke.jsonl"
    lines = fixture.read_text(encoding="utf-8").splitlines()
    assert lines
    for line in lines:
        case = json.loads(line)
        result = run_mission(
            MissionRequest(objective=case["objective"], dry_run=True),
            LocalJsonlSink(load_settings().traces_dir()),
        )
        assert result.status == TerminalStatus.DRY_RUN_COMPLETED
