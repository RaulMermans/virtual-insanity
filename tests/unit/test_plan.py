from __future__ import annotations

import pytest

from virtual_insanity.core.agent import _accumulate_usage
from virtual_insanity.core.contracts import (
    AnswerAcceptance,
    MissionRequest,
    OutputContract,
    TerminalStatus,
)
from virtual_insanity.core.errors import InvalidModelResponseError
from virtual_insanity.core.graph import run_mission
from virtual_insanity.core.plan import parse_mission_plan, structural_subgoal_complete
from virtual_insanity.core.progress import MAX_REPLANS, detect_no_progress
from virtual_insanity.models.base import ModelCompletion
from virtual_insanity.models.scripted import ScriptedProvider
from virtual_insanity.observability.events import EventType
from virtual_insanity.observability.local_sink import MemorySink

VALID_PLAN = {
    "objective": "Add two numbers",
    "subgoals": [
        {
            "id": "compute",
            "description": "use the calculator",
            "expected_evidence": ["values"],
            "completion_condition": "calculator returned a number",
        },
        {
            "id": "report",
            "description": "finish with the number",
            "depends_on": ["compute"],
            "expected_evidence": [],
            "completion_condition": "answer produced",
        },
    ],
}


def test_plan_rejects_permission_and_budget_fields() -> None:
    with pytest.raises(InvalidModelResponseError):
        parse_mission_plan({**VALID_PLAN, "max_steps": 99})
    with pytest.raises(InvalidModelResponseError):
        parse_mission_plan({**VALID_PLAN, "permissions": ["write"]})


def test_plan_rejects_unknown_and_cyclic_dependencies() -> None:
    with pytest.raises(InvalidModelResponseError):
        parse_mission_plan(
            {
                "objective": "x",
                "subgoals": [
                    {
                        "id": "a",
                        "description": "a",
                        "depends_on": ["missing"],
                        "completion_condition": "done",
                    }
                ],
            }
        )
    with pytest.raises(InvalidModelResponseError):
        parse_mission_plan(
            {
                "objective": "x",
                "subgoals": [
                    {
                        "id": "a",
                        "description": "a",
                        "depends_on": ["b"],
                        "completion_condition": "done",
                    },
                    {
                        "id": "b",
                        "description": "b",
                        "depends_on": ["a"],
                        "completion_condition": "done",
                    },
                ],
            }
        )


def test_successful_tool_does_not_false_complete_unrelated_subgoal() -> None:
    plan = parse_mission_plan(
        {
            "objective": "download then calculate",
            "subgoals": [
                {
                    "id": "fetch",
                    "description": "download the report",
                    "expected_evidence": ["download"],
                    "completion_condition": "file ingested",
                }
            ],
        }
    )
    assert not structural_subgoal_complete(
        plan.subgoals[0],
        observations=[
            {
                "tool_id": "calculator",
                "ok": True,
                "output": {"value": 4},
            }
        ],
        artifacts=[],
    )


def test_unauthorized_capability_in_plan_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VI_EXECUTION_STRATEGY", "plan_execute")
    sink = MemorySink()
    result = run_mission(
        MissionRequest(objective="Use vision", dry_run=False, max_steps=8, max_model_calls=8),
        sink,
        provider=ScriptedProvider(
            [
                ModelCompletion(
                    kind="plan",
                    provider="scripted",
                    model_id="scripted",
                    plan={
                        "objective": "Use vision",
                        "subgoals": [
                            {
                                "id": "see",
                                "description": "look at the desktop",
                                "required_capabilities": ["visual"],
                                "completion_condition": "screenshot",
                            }
                        ],
                    },
                ),
                ModelCompletion(
                    kind="plan",
                    provider="scripted",
                    model_id="scripted",
                    plan={
                        "objective": "Use vision",
                        "subgoals": [
                            {
                                "id": "see",
                                "description": "look at the desktop",
                                "required_capabilities": ["visual"],
                                "completion_condition": "screenshot",
                            }
                        ],
                    },
                ),
                ModelCompletion(
                    kind="plan",
                    provider="scripted",
                    model_id="scripted",
                    plan={
                        "objective": "Use vision",
                        "subgoals": [
                            {
                                "id": "see",
                                "description": "look at the desktop",
                                "required_capabilities": ["visual"],
                                "completion_condition": "screenshot",
                            }
                        ],
                    },
                ),
            ]
        ),
    )
    assert result.status == TerminalStatus.FAILED
    assert result.error is not None
    assert result.error.code == "recovery_exhausted"


def test_plan_execute_then_tool_then_finish(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VI_EXECUTION_STRATEGY", "plan_execute")
    sink = MemorySink()
    result = run_mission(
        MissionRequest(
            objective="Calculate 2+2",
            dry_run=False,
            acceptance=AnswerAcceptance(exact="4"),
        ),
        sink,
        provider=ScriptedProvider(
            [
                ModelCompletion(
                    kind="plan",
                    provider="scripted",
                    model_id="scripted",
                    plan=VALID_PLAN,
                ),
                ModelCompletion(
                    kind="tool",
                    provider="scripted",
                    model_id="scripted",
                    tool_id="calculator",
                    arguments={"expression": "2 + 2"},
                ),
                ModelCompletion(
                    kind="finish",
                    provider="scripted",
                    model_id="scripted",
                    answer="4",
                    disposition="answer_produced",
                ),
            ]
        ),
    )
    assert result.status == TerminalStatus.SUCCEEDED
    assert any(event.node_id == "plan" for event in sink.events)


def test_premature_finish_missing_required_artifact(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VI_EXECUTION_STRATEGY", "plan_execute")
    result = run_mission(
        MissionRequest(
            objective="Write the total",
            dry_run=False,
            workspace_write=True,
            output_schema=OutputContract(kind="object", artifact_fields=["total"]),
            max_steps=8,
            max_model_calls=8,
            max_tool_calls=8,
        ),
        MemorySink(),
        provider=ScriptedProvider(
            [
                ModelCompletion(
                    kind="plan",
                    provider="scripted",
                    model_id="scripted",
                    plan={
                        "objective": "Write the total",
                        "subgoals": [
                            {
                                "id": "write",
                                "description": "write artifact",
                                "expected_evidence": ["artifact"],
                                "required_capabilities": ["programmatic"],
                                "completion_condition": "artifact exists",
                            }
                        ],
                    },
                ),
                ModelCompletion(
                    kind="finish",
                    provider="scripted",
                    model_id="scripted",
                    answer="1",
                    disposition="objective_completed",
                ),
                ModelCompletion(
                    kind="tool",
                    provider="scripted",
                    model_id="scripted",
                    tool_id="artifact_write",
                    arguments={
                        "relative_path": "artifacts/total.json",
                        "content": '{"total": 1}',
                    },
                ),
                ModelCompletion(
                    kind="finish",
                    provider="scripted",
                    model_id="scripted",
                    answer="1",
                    disposition="objective_completed",
                ),
            ]
        ),
    )
    assert result.artifacts


def test_unbounded_replan_is_capped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VI_EXECUTION_STRATEGY", "plan_execute")
    monkeypatch.setenv("VI_EXPERIMENTAL_PROGRESS_RECOVERY", "true")
    bad = ModelCompletion(
        kind="plan",
        provider="scripted",
        model_id="scripted",
        plan={**VALID_PLAN, "max_steps": 99},
    )
    sink = MemorySink()
    result = run_mission(
        MissionRequest(
            objective="never plan",
            dry_run=False,
            max_steps=16,
            max_model_calls=16,
        ),
        sink,
        provider=ScriptedProvider([bad] * 12),
    )
    assert result.status == TerminalStatus.FAILED
    assert result.error is not None
    assert result.error.code == "recovery_exhausted"
    plan_starts = sum(
        1
        for event in sink.events
        if event.event_type is EventType.MODEL_STARTED and event.node_id == "plan"
    )
    assert plan_starts <= MAX_REPLANS + 1


def test_token_usage_accumulates_instead_of_replacing() -> None:
    state = {"tokens_used": 10, "tokens_usage_known": True}
    first = ModelCompletion(
        kind="plan",
        provider="scripted",
        model_id="scripted",
        usage_known=True,
        prompt_tokens=20,
        completion_tokens=5,
        plan=VALID_PLAN,
    )
    used, known = _accumulate_usage(state, first)  # type: ignore[arg-type]
    assert used == 35
    assert known is True
    state["tokens_used"] = used
    second = ModelCompletion(
        kind="finish",
        provider="scripted",
        model_id="scripted",
        usage_known=True,
        prompt_tokens=40,
        completion_tokens=3,
    )
    used2, _ = _accumulate_usage(state, second)  # type: ignore[arg-type]
    assert used2 == 78
    unknown = ModelCompletion(
        kind="finish",
        provider="scripted",
        model_id="scripted",
        usage_known=False,
    )
    used3, known3 = _accumulate_usage({"tokens_used": 8, "tokens_usage_known": True}, unknown)  # type: ignore[arg-type]
    assert used3 == 8
    assert known3 is False


def test_page_oscillation_without_new_facts_is_no_progress() -> None:
    pages = []
    for _ in range(4):
        pages.append(
            {
                "tool_id": "browser_navigate",
                "ok": True,
                "output": {"location": "/a.html", "title": "A", "generation": 1},
            }
        )
        pages.append(
            {
                "tool_id": "browser_navigate",
                "ok": True,
                "output": {"location": "/b.html", "title": "B", "generation": 1},
            }
        )
    assert detect_no_progress(pages, artifacts=[], required_artifact=False) == "no_progress"
