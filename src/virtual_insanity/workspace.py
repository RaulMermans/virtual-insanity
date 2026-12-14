"""Isolated per-mission workspace. Model sees file ids, not personal paths."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import re
import stat
import threading
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from virtual_insanity.core.contracts import RUN_ID_PATTERN
from virtual_insanity.core.errors import WorkspaceError

ALLOWED_SUFFIXES = {".txt", ".csv", ".json", ".pdf", ".md", ".png", ".mp3", ".py", ".xlsx"}
DOWNLOAD_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
CONTENT_TYPES = {
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".csv": "text/csv",
    ".json": "application/json",
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".mp3": "audio/mpeg",
    ".py": "text/x-python",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}
FORMAT_LIMITS = {
    ".txt": 2_000_000,
    ".md": 2_000_000,
    ".csv": 2_000_000,
    ".json": 2_000_000,
    ".pdf": 2_000_000,
    ".png": 4_000_000,
    ".mp3": 20_000_000,
    ".py": 512_000,
    ".xlsx": 8_000_000,
}
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
MAX_ZIP_ENTRIES = 200
MAX_ZIP_UNCOMPRESSED = 40_000_000
DIR_MODE = 0o700
INPUT_FILE_MODE = 0o400
OUTPUT_FILE_MODE = 0o600
NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)


@dataclass(frozen=True)
class WorkspaceLimits:
    max_file_count: int = 32
    max_file_bytes: int = 20_000_000
    max_workspace_bytes: int = 32_000_000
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
    closed: bool = False
    cancel_event: threading.Event = field(default_factory=threading.Event, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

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
        payload = json.dumps(self.manifest(), indent=2).encode("utf-8")
        dest = self.meta_dir / "manifest.json"
        if dest.exists() or dest.is_symlink():
            dest.unlink()
        _write_new_file(dest, payload, mode=OUTPUT_FILE_MODE)

    def snapshot(self) -> dict[str, Any]:
        return {
            "mission_id": self.mission_id,
            "root": str(self.root),
            "limits": {
                "max_file_count": self.limits.max_file_count,
                "max_file_bytes": self.limits.max_file_bytes,
                "max_workspace_bytes": self.limits.max_workspace_bytes,
                "max_artifact_count": self.limits.max_artifact_count,
                "max_output_bytes": self.limits.max_output_bytes,
            },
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
            "counter": self._counter,
            "closed": self.closed,
        }


def workspace_from_snapshot(payload: dict[str, Any]) -> Workspace:
    limits = WorkspaceLimits(**payload["limits"])
    workspace = Workspace(
        mission_id=str(payload["mission_id"]),
        root=Path(str(payload["root"])),
        limits=limits,
        closed=bool(payload.get("closed", False)),
    )
    workspace._counter = int(payload.get("counter", 0))
    for item in payload.get("files") or []:
        record = FileRecord(
            file_id=str(item["file_id"]),
            kind=str(item["kind"]),
            name=str(item["name"]),
            relative_path=str(item["relative_path"]),
            content_type=str(item["content_type"]),
            size_bytes=int(item["size_bytes"]),
            sha256=str(item["sha256"]),
        )
        workspace.files[record.file_id] = record
    return workspace


def close_workspace(workspace: Workspace) -> None:
    with workspace._lock:
        workspace.closed = True
        workspace.cancel_event.set()
        marker = workspace.meta_dir / "closed"
        if not marker.exists() and not marker.is_symlink():
            with contextlib.suppress(WorkspaceError):
                _write_new_file(marker, b"closed\n", mode=OUTPUT_FILE_MODE)


def writers_blocked(workspace: Workspace) -> bool:
    if workspace.closed or workspace.cancel_event.is_set():
        return True
    marker = workspace.meta_dir / "closed"
    return marker.is_file()


def format_byte_limit(suffix: str, limits: WorkspaceLimits) -> int:
    per_format = FORMAT_LIMITS.get(suffix)
    if per_format is None:
        raise WorkspaceError("unsupported file type", code="workspace_path_rejected")
    return min(per_format, limits.max_file_bytes)


def validate_payload(suffix: str, data: bytes) -> None:
    if suffix == ".png":
        if not data.startswith(PNG_MAGIC):
            raise WorkspaceError("png magic is missing", code="workspace_path_rejected")
        return
    if suffix == ".mp3":
        if data.startswith(b"ID3"):
            return
        if len(data) >= 2 and data[0] == 0xFF and (data[1] & 0xE0) == 0xE0:
            return
        raise WorkspaceError("mp3 header is missing", code="workspace_path_rejected")
    if suffix == ".py":
        if b"\x00" in data:
            raise WorkspaceError(
                "python source contains null bytes", code="workspace_path_rejected"
            )
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise WorkspaceError(
                "python source is not utf-8", code="workspace_path_rejected"
            ) from exc
        return
    if suffix == ".xlsx":
        _validate_xlsx(data)
        return
    if suffix == ".pdf" and not data.startswith(b"%PDF"):
        raise WorkspaceError("download content type rejected", code="workspace_path_rejected")


def _validate_xlsx(data: bytes) -> None:
    if not data.startswith(b"PK"):
        raise WorkspaceError("xlsx is not a zip container", code="workspace_path_rejected")
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise WorkspaceError("xlsx zip is invalid", code="workspace_path_rejected") from exc
    names = archive.namelist()
    if len(names) > MAX_ZIP_ENTRIES:
        raise WorkspaceError("xlsx has too many entries", code="workspace_limit")
    uncompressed = 0
    for info in archive.infolist():
        if info.file_size < 0 or info.compress_size < 0:
            raise WorkspaceError("xlsx zip is invalid", code="workspace_path_rejected")
        uncompressed += info.file_size
        if uncompressed > MAX_ZIP_UNCOMPRESSED:
            raise WorkspaceError("xlsx uncompressed size exceeds limit", code="workspace_limit")
        if ".." in Path(info.filename).parts:
            raise WorkspaceError("xlsx zip path rejected", code="workspace_path_rejected")
    required = {"[Content_Types].xml", "xl/workbook.xml"}
    if not required.issubset(set(names)):
        raise WorkspaceError(
            "xlsx workbook structure is incomplete", code="workspace_path_rejected"
        )


def _lstat(path: Path) -> os.stat_result:
    try:
        return path.lstat()
    except OSError as exc:
        raise WorkspaceError(f"unable to stat path: {exc}", code="workspace_path_rejected") from exc


def _reject_symlink(path: Path) -> None:
    if stat.S_ISLNK(_lstat(path).st_mode):
        raise WorkspaceError("symlinks are not accepted", code="workspace_path_rejected")


def _require_regular(info: os.stat_result) -> None:
    if not stat.S_ISREG(info.st_mode):
        raise WorkspaceError(
            "path is not a regular file",
            code="workspace_path_rejected",
        )


def _mkdir(path: Path, *, exist_ok: bool) -> None:
    if path.is_symlink():
        raise WorkspaceError("symlinks are not accepted", code="workspace_path_rejected")
    try:
        path.mkdir(mode=DIR_MODE, exist_ok=exist_ok)
    except FileExistsError as exc:
        if not exist_ok:
            raise WorkspaceError(
                "unexpected existing mission directory",
                code="workspace_path_rejected",
            ) from exc
        raise
    except OSError as exc:
        raise WorkspaceError(
            f"unable to create directory: {exc}", code="workspace_path_rejected"
        ) from exc
    if path.is_symlink():
        raise WorkspaceError("symlinks are not accepted", code="workspace_path_rejected")
    os.chmod(path, DIR_MODE)


def _write_new_file(path: Path, data: bytes, *, mode: int) -> None:
    if path.exists() or path.is_symlink():
        raise WorkspaceError(
            "refusing to overwrite existing path",
            code="workspace_path_rejected",
        )
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | NOFOLLOW
    try:
        fd = os.open(path, flags, mode)
    except OSError as exc:
        raise WorkspaceError(
            f"unable to create file: {exc}", code="workspace_path_rejected"
        ) from exc
    try:
        info = os.fstat(fd)
        _require_regular(info)
        written = 0
        while written < len(data):
            written += os.write(fd, data[written:])
        os.fsync(fd)
    finally:
        os.close(fd)
    os.chmod(path, mode)


def read_regular_file(path: Path, *, max_bytes: int) -> bytes:
    if path.is_symlink():
        raise WorkspaceError("symlinks are not accepted", code="workspace_path_rejected")
    flags = os.O_RDONLY | NOFOLLOW
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        raise WorkspaceError(f"unable to open file: {exc}", code="workspace_path_rejected") from exc
    try:
        info = os.fstat(fd)
        _require_regular(info)
        if info.st_size > max_bytes:
            raise WorkspaceError("input file exceeds size limit", code="workspace_limit")
        chunks: list[bytes] = []
        total = 0
        while True:
            piece = os.read(fd, min(65_536, max_bytes + 1 - total))
            if not piece:
                break
            total += len(piece)
            if total > max_bytes:
                raise WorkspaceError("input file exceeds size limit", code="workspace_limit")
            chunks.append(piece)
        return b"".join(chunks)
    finally:
        os.close(fd)


def contained_path(root: Path, relative: str) -> Path:
    rel = Path(relative)
    if rel.is_absolute() or ".." in rel.parts or rel.as_posix().startswith("/"):
        raise WorkspaceError("path rejected", code="workspace_path_rejected")
    current = root
    _reject_symlink(current)
    for part in rel.parts:
        current = current / part
        try:
            info = current.lstat()
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise WorkspaceError(str(exc), code="workspace_path_rejected") from exc
        if stat.S_ISLNK(info.st_mode):
            raise WorkspaceError("symlinks are not accepted", code="workspace_path_rejected")
    resolved = current.resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise WorkspaceError("path escapes workspace", code="workspace_path_rejected")
    return current


def create_workspace(
    mission_id: str,
    data_dir: Path,
    input_paths: list[str],
    *,
    limits: WorkspaceLimits | None = None,
) -> Workspace:
    if not RUN_ID_PATTERN.fullmatch(mission_id):
        raise WorkspaceError("invalid mission id", code="workspace_path_rejected")
    bounds = limits or WorkspaceLimits()
    if len(input_paths) > bounds.max_file_count:
        raise WorkspaceError("too many input files", code="workspace_limit")
    if data_dir.exists():
        _reject_symlink(data_dir)
    else:
        data_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(data_dir, DIR_MODE)
    data_resolved = data_dir.resolve()
    workspaces = data_resolved / "workspaces"
    _mkdir(workspaces, exist_ok=True)
    _reject_symlink(workspaces)
    root = workspaces / mission_id
    if root.exists() or root.is_symlink():
        raise WorkspaceError(
            "unexpected existing mission directory",
            code="workspace_path_rejected",
        )
    _mkdir(root, exist_ok=False)
    if not root.resolve().is_relative_to(data_resolved):
        raise WorkspaceError("workspace root escapes data dir", code="workspace_path_rejected")
    for child in ("inputs", "tmp", "artifacts", "meta"):
        _mkdir(root / child, exist_ok=False)
    workspace = Workspace(mission_id=mission_id, root=root, limits=bounds)
    for raw in input_paths:
        ingest_input(workspace, Path(raw))
    workspace.write_manifest()
    return workspace


def ingest_input(workspace: Workspace, source: Path) -> FileRecord:
    if not source.exists():
        raise WorkspaceError("input file is missing", code="workspace_path_rejected")
    _reject_symlink(source)
    info = _lstat(source)
    _require_regular(info)
    suffix = source.suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise WorkspaceError("unsupported file type", code="workspace_path_rejected")
    data = read_regular_file(source, max_bytes=format_byte_limit(suffix, workspace.limits))
    validate_payload(suffix, data)
    if workspace.total_bytes() + len(data) > workspace.limits.max_workspace_bytes:
        raise WorkspaceError("workspace size limit exceeded", code="workspace_limit")
    workspace._counter += 1
    file_id = f"in-{workspace._counter:03d}"
    dest = workspace.inputs_dir / f"{file_id}{suffix}"
    _write_new_file(dest, data, mode=INPUT_FILE_MODE)
    digest = hashlib.sha256(data).hexdigest()
    record = FileRecord(
        file_id=file_id,
        kind="input",
        name=source.name,
        relative_path=f"inputs/{dest.name}",
        content_type=CONTENT_TYPES[suffix],
        size_bytes=len(data),
        sha256=digest,
    )
    workspace.files[file_id] = record
    return record


def ingest_download(
    workspace: Workspace,
    *,
    filename: str,
    data: bytes,
    content_type: str,
) -> FileRecord:
    with workspace._lock:
        if writers_blocked(workspace):
            raise WorkspaceError("mission has terminated", code="workspace_path_rejected")
        name = Path(filename).name
        if not DOWNLOAD_NAME.fullmatch(name):
            raise WorkspaceError("unsafe download filename", code="workspace_path_rejected")
        suffix = Path(name).suffix.lower()
        if suffix not in ALLOWED_SUFFIXES:
            raise WorkspaceError("unsupported download type", code="workspace_path_rejected")
        expected = CONTENT_TYPES[suffix]
        mime = content_type.split(";")[0].strip().lower()
        allowed_mime = {expected, "*/*", "application/octet-stream"}
        if mime and mime not in allowed_mime:
            raise WorkspaceError("download content type rejected", code="workspace_path_rejected")
        validate_payload(suffix, data)
        limit = format_byte_limit(suffix, workspace.limits)
        if len(data) > limit:
            raise WorkspaceError("download exceeds size limit", code="workspace_limit")
        if workspace.total_bytes() + len(data) > workspace.limits.max_workspace_bytes:
            raise WorkspaceError("workspace size limit exceeded", code="workspace_limit")
        if len(workspace.files) >= workspace.limits.max_file_count:
            raise WorkspaceError("file count limit exceeded", code="workspace_limit")
        workspace._counter += 1
        file_id = f"in-{workspace._counter:03d}"
        dest = workspace.inputs_dir / f"{file_id}{suffix}"
        _write_new_file(dest, data, mode=INPUT_FILE_MODE)
        digest = hashlib.sha256(data).hexdigest()
        record = FileRecord(
            file_id=file_id,
            kind="download",
            name=name,
            relative_path=f"inputs/{dest.name}",
            content_type=expected,
            size_bytes=len(data),
            sha256=digest,
        )
        workspace.files[file_id] = record
        workspace.write_manifest()
        return record


def resolve_file(workspace: Workspace, file_id: str) -> Path:
    record = workspace.files.get(file_id)
    if record is None:
        raise WorkspaceError("unknown file id", code="workspace_path_rejected")
    path = contained_path(workspace.root, record.relative_path)
    info = _lstat(path)
    _require_regular(info)
    return path


def write_artifact(
    workspace: Workspace,
    relative_path: str,
    content: bytes,
    *,
    content_type: str,
) -> FileRecord:
    with workspace._lock:
        if writers_blocked(workspace):
            raise WorkspaceError("mission has terminated", code="workspace_path_rejected")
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
        dest = contained_path(workspace.artifacts_dir, rel.as_posix())
        dest.parent.mkdir(parents=True, exist_ok=True)
        os.chmod(dest.parent, DIR_MODE)
        if dest.parent.is_symlink():
            raise WorkspaceError("symlinks are not accepted", code="workspace_path_rejected")
        _write_new_file(dest, content, mode=OUTPUT_FILE_MODE)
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
        data = read_regular_file(path, max_bytes=workspace.limits.max_output_bytes)
        if len(data) != int(item.get("size_bytes", -1)):
            return False
        if hashlib.sha256(data).hexdigest() != item.get("sha256"):
            return False
        if record.relative_path != item.get("relative_path"):
            return False
    return True


def export_artifacts(workspace: Workspace, output_dir: Path) -> list[str]:
    if output_dir.exists():
        _reject_symlink(output_dir)
    target = output_dir.resolve()
    home = Path.home().resolve()
    if target == home or target == Path("/"):
        raise WorkspaceError("refusing to export into home or root", code="workspace_path_rejected")
    _mkdir(target, exist_ok=True)
    exported: list[str] = []
    failures: list[str] = []
    seen_dest: set[Path] = set()
    for record in workspace.files.values():
        if record.kind != "artifact":
            continue
        try:
            source = resolve_file(workspace, record.file_id)
            rel = Path(record.relative_path)
            nested = (
                Path(*rel.parts[1:])
                if rel.parts and rel.parts[0] == "artifacts"
                else Path(rel.name)
            )
            dest = contained_path(target, nested.as_posix())
            if dest in seen_dest:
                raise WorkspaceError("filename collision", code="workspace_path_rejected")
            seen_dest.add(dest)
            dest.parent.mkdir(parents=True, exist_ok=True)
            os.chmod(dest.parent, DIR_MODE)
            data = read_regular_file(source, max_bytes=workspace.limits.max_output_bytes)
            _write_new_file(dest, data, mode=OUTPUT_FILE_MODE)
            exported.append(nested.as_posix())
        except WorkspaceError as exc:
            failures.append(f"{record.file_id}: {exc}")
    if failures:
        raise WorkspaceError(
            "partial export failure: " + "; ".join(failures),
            code="workspace_export_partial",
        )
    return exported
