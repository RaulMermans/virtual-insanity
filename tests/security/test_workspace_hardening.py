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


def test_unknown_file_id_lists_valid_ids(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from virtual_insanity.core.errors import ToolError
    from virtual_insanity.tools.audio import AudioTranscribeInput, audio_transcribe_handler
    from virtual_insanity.tools.io import ToolContext
    from virtual_insanity.workspace import WorkspaceLimits, create_workspace

    source = tmp_path / "notes.txt"
    source.write_text("hello", encoding="utf-8")
    workspace = create_workspace(
        "ids00001", tmp_path / "data", [str(source)], limits=WorkspaceLimits()
    )
    context = ToolContext(workspace, write_allowed=False)
    try:
        audio_transcribe_handler(AudioTranscribeInput(file_id="recording.mp3"), context)
    except ToolError as exc:
        assert exc.code == "workspace_path_rejected"
        assert all(file_id in str(exc) for file_id in workspace.files)
    else:
        raise AssertionError("unknown file id must be rejected")


def test_valid_audio_id_without_weights_is_capability_unavailable(  # type: ignore[no-untyped-def]
    tmp_path, monkeypatch
) -> None:
    from virtual_insanity.core.errors import ToolError
    from virtual_insanity.tools.audio import AudioTranscribeInput, audio_transcribe_handler
    from virtual_insanity.tools.io import ToolContext
    from virtual_insanity.workspace import WorkspaceLimits, create_workspace

    monkeypatch.setenv("VI_AUDIO_WEIGHTS", str(tmp_path / "missing-weights"))
    source = tmp_path / "recording.mp3"
    source.write_bytes(b"ID3" + b"\x00" * 64)
    workspace = create_workspace(
        "ids00002", tmp_path / "data", [str(source)], limits=WorkspaceLimits()
    )
    file_id = next(iter(workspace.files))
    with pytest.raises(ToolError) as caught:
        audio_transcribe_handler(
            AudioTranscribeInput(file_id=file_id), ToolContext(workspace, write_allowed=False)
        )
    assert caught.value.code == "capability_unavailable"
