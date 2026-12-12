from __future__ import annotations

from pathlib import Path

import pytest

from virtual_insanity.core.errors import WorkspaceError
from virtual_insanity.workspace import create_workspace, export_artifacts, write_artifact


def test_export_does_not_overwrite(tmp_path: Path) -> None:
    workspace = create_workspace("export01", tmp_path / "data", [])
    write_artifact(workspace, "report.txt", b"new", content_type="text/plain")
    out = tmp_path / "out"
    out.mkdir()
    (out / "report.txt").write_text("old", encoding="utf-8")
    with pytest.raises(WorkspaceError, match="partial export"):
        export_artifacts(workspace, out)
    assert (out / "report.txt").read_text(encoding="utf-8") == "old"


def test_export_rejects_destination_symlink(tmp_path: Path) -> None:
    workspace = create_workspace("export02", tmp_path / "data", [])
    write_artifact(workspace, "a.txt", b"x", content_type="text/plain")
    real = tmp_path / "real-out"
    real.mkdir()
    link = tmp_path / "link-out"
    link.symlink_to(real)
    with pytest.raises(WorkspaceError, match="symlink"):
        export_artifacts(workspace, link)


def test_export_preserves_nested_paths(tmp_path: Path) -> None:
    workspace = create_workspace("export03", tmp_path / "data", [])
    write_artifact(workspace, "nested/one.txt", b"a", content_type="text/plain")
    write_artifact(workspace, "other/one.txt", b"b", content_type="text/plain")
    out = tmp_path / "out"
    exported = export_artifacts(workspace, out)
    assert "nested/one.txt" in exported
    assert "other/one.txt" in exported
    assert (out / "nested" / "one.txt").read_bytes() == b"a"
    assert (out / "other" / "one.txt").read_bytes() == b"b"


def test_export_rejects_filename_collision_tracking(tmp_path: Path) -> None:
    workspace = create_workspace("export04", tmp_path / "data", [])
    write_artifact(workspace, "keep.txt", b"ok", content_type="text/plain")
    out = tmp_path / "out"
    export_artifacts(workspace, out)
    with pytest.raises(WorkspaceError, match=r"overwrite|partial"):
        export_artifacts(workspace, out)
