from __future__ import annotations

import time
from pathlib import Path

import pytest

from virtual_insanity.core.errors import ToolError
from virtual_insanity.tools import isolated
from virtual_insanity.workspace import create_workspace


def test_timed_out_isolated_worker_does_not_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = create_workspace("isolat01", tmp_path / "data", [])
    marker = workspace.artifacts_dir / "late.txt"

    def slow_worker(queue, tool_id, arguments, snapshot, write_allowed):  # type: ignore[no-untyped-def]
        time.sleep(2)
        marker.write_text("late", encoding="utf-8")
        queue.put(
            ("ok", {"relative_path": "late.txt", "content": "late", "content_type": "text/plain"})
        )

    monkeypatch.setattr(isolated, "_worker", slow_worker)
    started = time.monotonic()
    with pytest.raises(ToolError, match="timed out"):
        isolated.run_isolated(
            "artifact_write",
            {"relative_path": "late.txt", "content": "late"},
            timeout_seconds=0.2,
            workspace=workspace,
            write_allowed=True,
        )
    elapsed = time.monotonic() - started
    assert elapsed < 1.5
    time.sleep(0.4)
    assert not marker.exists()
    assert "late.txt" not in {
        item.name for item in workspace.files.values() if item.kind == "artifact"
    }


def test_post_termination_write_rejected(tmp_path: Path) -> None:
    workspace = create_workspace("isolat02", tmp_path / "data", [])
    isolated.terminate_workspace(workspace)
    with pytest.raises(ToolError, match="terminated"):
        isolated.run_isolated(
            "artifact_write",
            {"relative_path": "x.txt", "content": "x", "content_type": "text/plain"},
            timeout_seconds=1.0,
            workspace=workspace,
            write_allowed=True,
        )
