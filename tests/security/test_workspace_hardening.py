from __future__ import annotations

from pathlib import Path

import pytest

from virtual_insanity.core.errors import WorkspaceError
from virtual_insanity.workspace import (
    close_workspace,
    create_workspace,
    read_regular_file,
    resolve_file,
    write_artifact,
)


def test_invalid_run_id_rejected(tmp_path: Path) -> None:
    with pytest.raises(WorkspaceError, match="invalid mission"):
        create_workspace("../etc", tmp_path / "data", [])


def test_existing_mission_directory_rejected(tmp_path: Path) -> None:
    create_workspace("hardn001", tmp_path / "data", [])
    with pytest.raises(WorkspaceError, match="existing mission"):
        create_workspace("hardn001", tmp_path / "data", [])


def test_internal_symlink_file_rejected(tmp_path: Path) -> None:
    source = tmp_path / "ok.txt"
    source.write_text("hello", encoding="utf-8")
    workspace = create_workspace("hardn002", tmp_path / "data", [str(source)])
    target = resolve_file(workspace, "in-001")
    outside = tmp_path / "secret.txt"
    outside.write_text("secret", encoding="utf-8")
    target.unlink()
    target.symlink_to(outside)
    with pytest.raises(WorkspaceError, match="symlink"):
        resolve_file(workspace, "in-001")


def test_closed_workspace_rejects_writes(tmp_path: Path) -> None:
    workspace = create_workspace("hardn003", tmp_path / "data", [])
    close_workspace(workspace)
    with pytest.raises(WorkspaceError, match="terminated"):
        write_artifact(workspace, "late.txt", b"nope", content_type="text/plain")


def test_byte_limit_enforced_on_read(tmp_path: Path) -> None:
    path = tmp_path / "tiny.txt"
    path.write_bytes(b"abcdef")
    with pytest.raises(WorkspaceError, match="size"):
        read_regular_file(path, max_bytes=3)
