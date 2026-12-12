"""Isolated per-mission workspace. Model sees file ids, not personal paths."""

from __future__ import annotations

import hashlib
import json
import os
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from virtual_insanity.core.errors import WorkspaceError

ALLOWED_SUFFIXES = {".txt", ".csv", ".json", ".pdf", ".md"}
CONTENT_TYPES = {
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".csv": "text/csv",
    ".json": "application/json",
    ".pdf": "application/pdf",
}


@dataclass(frozen=True)
class WorkspaceLimits:
    max_file_count: int = 32
    max_file_bytes: int = 2_000_000
    max_workspace_bytes: int = 8_000_000
    max_artifact_count: int = 8
    max_output_bytes: int = 1_000_000


@dataclass
class FileRecord:
    file_id: str
    kind: str
    name: str
    relative_path: str
    content_type: str
    size_bytes: int
    sha256: str


@dataclass
class Workspace:
    mission_id: str
    root: Path
    limits: WorkspaceLimits = field(default_factory=WorkspaceLimits)
    files: dict[str, FileRecord] = field(default_factory=dict)
    _counter: int = 0

    @property
    def inputs_dir(self) -> Path:
        return self.root / "inputs"

    @property
    def tmp_dir(self) -> Path:
        return self.root / "tmp"

    @property
    def artifacts_dir(self) -> Path:
        return self.root / "artifacts"

    @property
    def meta_dir(self) -> Path:
        return self.root / "meta"

    def total_bytes(self) -> int:
        return sum(item.size_bytes for item in self.files.values())

    def manifest(self) -> dict[str, Any]:
        return {
            "workspace_id": self.mission_id,
            "files": [
                {
                    "file_id": item.file_id,
                    "kind": item.kind,
                    "name": item.name,
                    "relative_path": item.relative_path,
                    "content_type": item.content_type,
                    "size_bytes": item.size_bytes,
                    "sha256": item.sha256,
                }
                for item in self.files.values()
            ],
        }

    def write_manifest(self) -> None:
        payload = json.dumps(self.manifest(), indent=2)
        (self.meta_dir / "manifest.json").write_text(payload, encoding="utf-8")


def _lstat_file(path: Path) -> os.stat_result:
    try:
        return path.lstat()
    except OSError as exc:
        raise WorkspaceError(f"unable to stat path: {exc}", code="workspace_path_rejected") from exc


def _reject_symlink(path: Path) -> None:
    info = _lstat_file(path)
    if stat.S_ISLNK(info.st_mode):
        raise WorkspaceError("symlinks are not accepted", code="workspace_path_rejected")


def create_workspace(
    mission_id: str,
    data_dir: Path,
    input_paths: list[str],
    *,
    limits: WorkspaceLimits | None = None,
) -> Workspace:
    bounds = limits or WorkspaceLimits()
    if len(input_paths) > bounds.max_file_count:
        raise WorkspaceError("too many input files", code="workspace_limit")
    root = (data_dir / "workspaces" / mission_id).resolve()
    if not root.is_relative_to(data_dir.resolve()):
        raise WorkspaceError("workspace root escapes data dir", code="workspace_path_rejected")
    for child in ("inputs", "tmp", "artifacts", "meta"):
        (root / child).mkdir(parents=True, exist_ok=True)
    workspace = Workspace(mission_id=mission_id, root=root, limits=bounds)
    for raw in input_paths:
        ingest_input(workspace, Path(raw))
    workspace.write_manifest()
    return workspace


def ingest_input(workspace: Workspace, source: Path) -> FileRecord:
    if not source.exists():
        raise WorkspaceError("input file is missing", code="workspace_path_rejected")
    _reject_symlink(source)
    if not source.is_file():
        raise WorkspaceError("input is not a regular file", code="workspace_path_rejected")
    suffix = source.suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise WorkspaceError("unsupported file type", code="workspace_path_rejected")
    size = source.stat().st_size
    if size > workspace.limits.max_file_bytes:
        raise WorkspaceError("input file exceeds size limit", code="workspace_limit")
    if workspace.total_bytes() + size > workspace.limits.max_workspace_bytes:
        raise WorkspaceError("workspace size limit exceeded", code="workspace_limit")
    workspace._counter += 1
    file_id = f"in-{workspace._counter:03d}"
    name = source.name
    dest = workspace.inputs_dir / f"{file_id}{suffix}"
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(source, flags)
    try:
        data = os.read(fd, workspace.limits.max_file_bytes + 1)
    finally:
        os.close(fd)
    if len(data) > workspace.limits.max_file_bytes:
        raise WorkspaceError("input file exceeds size limit", code="workspace_limit")
    dest.write_bytes(data)
    dest.chmod(0o400)
    digest = hashlib.sha256(data).hexdigest()
    record = FileRecord(
        file_id=file_id,
        kind="input",
        name=name,
        relative_path=f"inputs/{dest.name}",
        content_type=CONTENT_TYPES[suffix],
        size_bytes=len(data),
        sha256=digest,
    )
    workspace.files[file_id] = record
    return record


def resolve_file(workspace: Workspace, file_id: str) -> Path:
    record = workspace.files.get(file_id)
    if record is None:
        raise WorkspaceError("unknown file id", code="workspace_path_rejected")
    path = (workspace.root / record.relative_path).resolve()
    if not path.is_relative_to(workspace.root.resolve()):
        raise WorkspaceError("path escapes workspace", code="workspace_path_rejected")
    _reject_symlink(path)
    return path


def write_artifact(
    workspace: Workspace,
    relative_path: str,
    content: bytes,
    *,
    content_type: str,
) -> FileRecord:
    if len(workspace.files) >= workspace.limits.max_file_count:
        raise WorkspaceError("file count limit exceeded", code="workspace_limit")
    artifact_count = sum(1 for item in workspace.files.values() if item.kind == "artifact")
    if artifact_count >= workspace.limits.max_artifact_count:
        raise WorkspaceError("artifact count limit exceeded", code="workspace_limit")
    if len(content) > workspace.limits.max_output_bytes:
        raise WorkspaceError("artifact exceeds output size limit", code="workspace_limit")
    if workspace.total_bytes() + len(content) > workspace.limits.max_workspace_bytes:
        raise WorkspaceError("workspace size limit exceeded", code="workspace_limit")
    rel = Path(relative_path)
    if rel.is_absolute() or ".." in rel.parts or rel.as_posix().startswith("/"):
        raise WorkspaceError("artifact path rejected", code="workspace_path_rejected")
    dest = (workspace.artifacts_dir / rel).resolve()
    if not dest.is_relative_to(workspace.artifacts_dir.resolve()):
        raise WorkspaceError("artifact path escapes workspace", code="workspace_path_rejected")
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() or dest.is_symlink():
        raise WorkspaceError(
            "refusing to overwrite existing artifact path",
            code="workspace_path_rejected",
        )
    dest.write_bytes(content)
    dest.chmod(0o600)
    workspace._counter += 1
    file_id = f"out-{workspace._counter:03d}"
    digest = hashlib.sha256(content).hexdigest()
    suffix = dest.suffix.lower()
    record = FileRecord(
        file_id=file_id,
        kind="artifact",
        name=dest.name,
        relative_path=f"artifacts/{rel.as_posix()}",
        content_type=content_type or CONTENT_TYPES.get(suffix, "application/octet-stream"),
        size_bytes=len(content),
        sha256=digest,
    )
    workspace.files[file_id] = record
    workspace.write_manifest()
    return record


def verify_artifacts(workspace: Workspace, artifacts: list[dict[str, Any]]) -> bool:
    for item in artifacts:
        file_id = str(item.get("artifact_id") or "")
        record = workspace.files.get(file_id)
        if record is None or record.kind != "artifact":
            return False
        path = resolve_file(workspace, file_id)
        data = path.read_bytes()
        if len(data) != int(item.get("size_bytes", -1)):
            return False
        if hashlib.sha256(data).hexdigest() != item.get("sha256"):
            return False
        if record.relative_path != item.get("relative_path"):
            return False
    return True


def export_artifacts(workspace: Workspace, output_dir: Path) -> None:
    target = output_dir.resolve()
    home = Path.home().resolve()
    if target == home or target == Path("/"):
        raise WorkspaceError("refusing to export into home or root", code="workspace_path_rejected")
    target.mkdir(parents=True, exist_ok=True)
    for record in workspace.files.values():
        if record.kind != "artifact":
            continue
        source = resolve_file(workspace, record.file_id)
        dest = (target / Path(record.relative_path).name).resolve()
        if not dest.is_relative_to(target):
            raise WorkspaceError("export path escapes output dir", code="workspace_path_rejected")
        dest.write_bytes(source.read_bytes())
