from __future__ import annotations

from virtual_insanity.core.contracts import ExecutionMode, MissionRequest, TerminalStatus
from virtual_insanity.core.graph import run_mission
from virtual_insanity.models.base import ModelCompletion
from virtual_insanity.models.scripted import ScriptedProvider
from virtual_insanity.observability.local_sink import MemorySink
from virtual_insanity.tools.registry import select_tools


def test_write_tools_hidden_without_permission() -> None:
    visible = select_tools(
        supported_tools=["calculator", "artifact_write"],
        modality=ExecutionMode.PROGRAMMATIC,
        workspace_present=True,
        write_allowed=False,
        allow_workspace_write=True,
    )
    assert "calculator" in visible
    assert "artifact_write" not in visible


def test_workspace_tools_hidden_without_workspace() -> None:
    visible = select_tools(
        supported_tools=["file_read", "calculator"],
        modality=ExecutionMode.PROGRAMMATIC,
        workspace_present=False,
        write_allowed=False,
        allow_workspace_write=False,
    )
    assert "calculator" in visible
    assert "file_read" not in visible


def test_premature_finish_with_inputs_recovers_once(tmp_path) -> None:  # type: ignore[no-untyped-def]
    source = tmp_path / "sales.csv"
    source.write_text("year,revenue\n2024,1\n", encoding="utf-8")
    result = run_mission(
        MissionRequest(
            objective="sum revenue",
            dry_run=False,
            input_paths=[str(source)],
            max_steps=6,
        ),
        MemorySink(),
        provider=ScriptedProvider(
            [
                ModelCompletion(
                    kind="finish",
                    provider="scripted",
                    model_id="scripted",
                    answer="1",
                ),
                ModelCompletion(
                    kind="finish",
                    provider="scripted",
                    model_id="scripted",
                    answer="1",
                ),
            ]
        ),
    )
    assert result.status is TerminalStatus.COMPLETED
    assert result.verification_status.value == "unverifiable"
    assert result.steps_executed >= 2
