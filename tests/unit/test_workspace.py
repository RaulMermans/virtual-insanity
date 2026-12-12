from __future__ import annotations

from pathlib import Path

import pytest

from virtual_insanity.core.errors import WorkspaceError
from virtual_insanity.workspace import WorkspaceLimits, create_workspace, write_artifact


def test_workspace_copies_inputs_without_exposing_source(tmp_path: Path) -> None:
    source = tmp_path / "sales.csv"
    source.write_text("a,b\n1,2\n", encoding="utf-8")
    workspace = create_workspace("worksp01", tmp_path / "data", [str(source)])
    manifest = workspace.manifest()
    blob = str(manifest)
    assert "file_id" in blob
    assert str(source) not in blob
    assert workspace.files["in-001"].name == "sales.csv"


def test_symlink_input_rejected(tmp_path: Path) -> None:
    real = tmp_path / "real.csv"
    real.write_text("a\n1\n", encoding="utf-8")
    link = tmp_path / "link.csv"
    link.symlink_to(real)
    with pytest.raises(WorkspaceError, match="symlink"):
        create_workspace("worksp02", tmp_path / "data", [str(link)])


def test_traversal_artifact_rejected(tmp_path: Path) -> None:
    workspace = create_workspace("worksp03", tmp_path / "data", [])
    with pytest.raises(WorkspaceError):
        write_artifact(workspace, "../escape.txt", b"nope", content_type="text/plain")


def test_file_size_limit(tmp_path: Path) -> None:
    huge = tmp_path / "huge.txt"
    huge.write_bytes(b"x" * 100)
    with pytest.raises(WorkspaceError, match="size"):
        create_workspace(
            "worksp04",
            tmp_path / "data",
            [str(huge)],
            limits=WorkspaceLimits(max_file_bytes=10),
        )
