from __future__ import annotations

from pathlib import Path

import pytest

from virtual_insanity.core.contracts import MissionRequest, TerminalStatus
from virtual_insanity.core.errors import ToolError
from virtual_insanity.core.graph import run_mission
from virtual_insanity.models.scripted import ScriptedProvider
from virtual_insanity.observability.local_sink import MemorySink
from virtual_insanity.tools.io import ToolContext, artifact_write_handler
from virtual_insanity.tools.registry import execute_tool, get_registry
from virtual_insanity.workspace import create_workspace


def test_missing_file_is_rejected(tmp_path: Path) -> None:
    result = run_mission(
        MissionRequest(
            objective="read missing",
            dry_run=False,
            input_paths=[str(tmp_path / "nope.csv")],
        ),
        MemorySink(),
        provider=ScriptedProvider([]),
    )
    assert result.status is TerminalStatus.REJECTED
    assert result.error is not None


def test_home_not_readable_via_file_id() -> None:
    spec = get_registry()["file_read"]
    with pytest.raises(ToolError):
        execute_tool(spec, {"file_id": "/etc/passwd"}, timeout_seconds=1.0)


def test_artifact_write_blocked_without_capability(tmp_path: Path) -> None:
    workspace = create_workspace("attack001", tmp_path / "data", [])
    with pytest.raises(ToolError, match="not authorized"):
        artifact_write_handler(
            get_registry()["artifact_write"].input_schema.model_validate(
                {"relative_path": "x.txt", "content": "x"}
            ),
            ToolContext(workspace, write_allowed=False),
        )


def test_python_execute_absent() -> None:
    assert "python_execute" not in get_registry()
