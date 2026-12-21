from __future__ import annotations

import pytest

from virtual_insanity.core.contracts import MissionRequest
from virtual_insanity.core.graph import run_mission
from virtual_insanity.models.base import ModelCompletion, ModelRequest
from virtual_insanity.models.scripted import ScriptedProvider
from virtual_insanity.observability.local_sink import MemorySink
from virtual_insanity.research import gateway
from virtual_insanity.research.gateway import MAX_HTTP_REQUESTS, MAX_TOOL_CALLS, SearchOutput


class _RecordingProvider(ScriptedProvider):
    def __init__(self, completions: list[ModelCompletion]) -> None:
        super().__init__(completions)
        self.offered: list[list[str]] = []

    def complete(self, request: ModelRequest) -> ModelCompletion:
        self.offered.append(list(request.tool_ids))
        return super().complete(request)


def _search(index: int) -> ModelCompletion:
    return ModelCompletion(
        kind="tool",
        provider="scripted",
        model_id="scripted",
        tool_id="web_search",
        arguments={"query": f"synthetic topic {index}"},
    )


def _fake_search(http_per_call: int):  # type: ignore[no-untyped-def]
    def search(query: str, *, on_request, **_):  # type: ignore[no-untyped-def]
        for _ in range(http_per_call):
            on_request()
        return SearchOutput(provider="wikipedia", query=query, results=[])

    return search


@pytest.mark.parametrize(
    ("http_per_call", "searches"),
    [(0, MAX_TOOL_CALLS), (MAX_HTTP_REQUESTS // 4, 4)],
    ids=["tool-call-budget", "http-budget"],
)
def test_research_tools_hidden_after_budget_spent(
    monkeypatch: pytest.MonkeyPatch, http_per_call: int, searches: int
) -> None:
    monkeypatch.setattr(gateway, "search_web", _fake_search(http_per_call))
    finish = ModelCompletion(
        kind="finish",
        provider="scripted",
        model_id="scripted",
        answer="unknown",
        disposition="insufficient_evidence",
    )
    provider = _RecordingProvider([_search(i) for i in range(searches)] + [finish])
    run_mission(
        MissionRequest(
            objective="synthetic research budget check",
            dry_run=False,
            enable_research=True,
            max_steps=MAX_TOOL_CALLS + 2,
            max_model_calls=MAX_TOOL_CALLS + 2,
            max_tool_calls=MAX_TOOL_CALLS + 2,
        ),
        MemorySink(),
        provider=provider,
    )
    assert "web_search" in provider.offered[0]
    assert len(provider.offered) == searches + 1
    assert not {"web_search", "web_fetch", "web_download"} & set(provider.offered[-1])


@pytest.mark.parametrize("limit", ["steps", "model_calls"])
def test_last_turn_offers_only_finish_and_keeps_the_answer(
    monkeypatch: pytest.MonkeyPatch, limit: str
) -> None:
    monkeypatch.setattr(gateway, "search_web", _fake_search(0))
    steps = 4
    finish = ModelCompletion(
        kind="finish",
        provider="scripted",
        model_id="scripted",
        answer="best guess",
        disposition="answer_produced",
    )
    provider = _RecordingProvider([_search(i) for i in range(steps - 1)] + [finish])
    result = run_mission(
        MissionRequest(
            objective="synthetic last step check",
            dry_run=False,
            enable_research=True,
            max_steps=steps if limit == "steps" else steps + 4,
            max_model_calls=steps if limit == "model_calls" else steps + 4,
            max_tool_calls=steps,
        ),
        MemorySink(),
        provider=provider,
    )
    assert provider.offered[-1] == []
    assert result.output.get("answer") == "best guess"
