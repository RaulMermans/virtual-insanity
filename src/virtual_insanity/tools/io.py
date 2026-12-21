"""Workspace-scoped programmatic tools. No host-path access."""

from __future__ import annotations

import csv
import io
import json
import re
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from virtual_insanity.core.errors import ToolError, WorkspaceError
from virtual_insanity.workspace import Workspace, read_regular_file, resolve_file, write_artifact

SAFE_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
MAX_TEXT = 8_000


class ToolContext:
    def __init__(
        self,
        workspace: Workspace | None,
        *,
        write_allowed: bool,
        browser: object | None = None,
        research: object | None = None,
        desktop: object | None = None,
    ) -> None:
        self.workspace = workspace
        self.write_allowed = write_allowed
        self.browser = browser
        self.research = research
        self.desktop = desktop


def _workspace(context: ToolContext | None) -> Workspace:
    if context is None or context.workspace is None:
        raise ToolError("workspace is required", code="workspace_error")
    return context.workspace


class EmptyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ListOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    files: list[dict[str, object]]


class FileReadInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str = Field(min_length=1, max_length=32)
    offset: int = Field(default=0, ge=0)
    max_chars: int = Field(default=4000, ge=1, le=MAX_TEXT)


class FileReadOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str
    content: str
    truncated: bool
    content_type: str


class PdfInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str = Field(min_length=1, max_length=32)
    max_pages: int = Field(default=8, ge=1, le=32)
    max_chars: int = Field(default=4000, ge=1, le=MAX_TEXT)


class PdfOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str
    text: str
    truncated: bool
    page_count: int


class CsvInspectInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str = Field(min_length=1, max_length=32)


class CsvInspectOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str
    columns: list[str]
    row_count: int
    sample: list[dict[str, str]]


class CsvPredicate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    column: str = Field(min_length=1, max_length=64)
    op: Literal["eq", "ne", "gt", "lt", "ge", "le", "contains"]
    value: str = Field(max_length=256)


class CsvAggregate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    column: str = Field(min_length=1, max_length=64)
    fn: Literal["sum", "avg", "min", "max", "count"]


class CsvQueryInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str = Field(min_length=1, max_length=32)
    select: list[str] = Field(default_factory=list)
    where: list[CsvPredicate] = Field(default_factory=list)
    group_by: str | None = Field(default=None, max_length=64)
    aggregate: CsvAggregate | None = None
    limit: int = Field(default=20, ge=1, le=100)
    offset: int = Field(default=0, ge=0)

    @field_validator("select")
    @classmethod
    def select_bound(cls, value: list[str]) -> list[str]:
        if len(value) > 16:
            raise ValueError("too many columns")
        return value


class CsvQueryOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str
    rows: list[dict[str, object]]
    truncated: bool


class JsonQueryInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str = Field(min_length=1, max_length=32)
    path: str = Field(default="", max_length=256)
    limit: int = Field(default=20, ge=1, le=100)


class JsonQueryOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str
    value: object
    truncated: bool


class ArtifactWriteInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    relative_path: str = Field(min_length=1, max_length=128)
    content: str = Field(min_length=1, max_length=100_000)
    content_type: str = Field(default="text/plain", max_length=64)


class ArtifactWriteOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    artifact_id: str
    relative_path: str
    content_type: str
    size_bytes: int
    sha256: str


def workspace_list_handler(payload: BaseModel, context: ToolContext | None) -> dict[str, Any]:
    EmptyInput.model_validate(payload.model_dump())
    workspace = _workspace(context)
    files = [
        {
            "file_id": item.file_id,
            "kind": item.kind,
            "name": item.name,
            "content_type": item.content_type,
            "size_bytes": item.size_bytes,
        }
        for item in workspace.files.values()
    ]
    return ListOutput(files=files).model_dump()


def unknown_file_id(workspace: Any) -> ToolError:
    """Actionable rejection: name the ids the model may use instead."""
    valid = ", ".join(sorted(workspace.files)) or "none"
    return ToolError(
        f"unknown file id; valid file_id values: {valid}", code="workspace_path_rejected"
    )


def file_read_handler(payload: BaseModel, context: ToolContext | None) -> dict[str, Any]:
    data = FileReadInput.model_validate(payload.model_dump())
    workspace = _workspace(context)
    record = workspace.files.get(data.file_id)
    if record is None:
        raise unknown_file_id(workspace)
    suffix = Path(record.name).suffix.lower()
    if suffix in {".png", ".mp3", ".xlsx", ".pdf"}:
        raise ToolError(
            f"use a specialized tool for {suffix} files",
            code="tool_error",
        )
    path = resolve_file(workspace, data.file_id)
    text = read_regular_file(path, max_bytes=workspace.limits.max_file_bytes).decode(
        "utf-8", errors="replace"
    )
    sliced = text[data.offset : data.offset + data.max_chars]
    truncated = data.offset + len(sliced) < len(text)
    return FileReadOutput(
        file_id=data.file_id,
        content=sliced,
        truncated=truncated,
        content_type=record.content_type,
    ).model_dump()


def pdf_extract_handler(payload: BaseModel, context: ToolContext | None) -> dict[str, Any]:
    data = PdfInput.model_validate(payload.model_dump())
    workspace = _workspace(context)
    path = resolve_file(workspace, data.file_id)
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise ToolError("pdf support is not installed", code="tool_error") from exc
    try:
        raw = read_regular_file(path, max_bytes=workspace.limits.max_file_bytes)
        reader = PdfReader(io.BytesIO(raw), strict=False)
    except Exception as exc:
        raise ToolError("pdf could not be parsed", code="tool_error") from exc
    pages = min(len(reader.pages), data.max_pages)
    chunks: list[str] = []
    total = 0
    truncated = len(reader.pages) > pages
    for index in range(pages):
        text = reader.pages[index].extract_text() or ""
        if total + len(text) > data.max_chars:
            chunks.append(text[: data.max_chars - total])
            truncated = True
            break
        chunks.append(text)
        total += len(text)
    return PdfOutput(
        file_id=data.file_id,
        text="\n".join(chunks),
        truncated=truncated,
        page_count=len(reader.pages),
    ).model_dump()


def _read_csv(workspace: Workspace, file_id: str) -> tuple[list[str], list[dict[str, str]]]:
    path = resolve_file(workspace, file_id)
    raw = read_regular_file(path, max_bytes=workspace.limits.max_file_bytes).decode(
        "utf-8", errors="replace"
    )
    reader = csv.DictReader(io.StringIO(raw))
    if reader.fieldnames is None:
        raise ToolError("csv has no header", code="tool_error")
    columns = [name for name in reader.fieldnames if name]
    rows = []
    for row in reader:
        rows.append({key: (row.get(key) or "") for key in columns})
        if len(rows) > 10_000:
            raise ToolError("csv exceeds row limit", code="workspace_limit")
    return columns, rows


def csv_inspect_handler(payload: BaseModel, context: ToolContext | None) -> dict[str, Any]:
    data = CsvInspectInput.model_validate(payload.model_dump())
    columns, rows = _read_csv(_workspace(context), data.file_id)
    return CsvInspectOutput(
        file_id=data.file_id,
        columns=columns,
        row_count=len(rows),
        sample=rows[:5],
    ).model_dump()


def _cell_number(value: str) -> float | None:
    try:
        return float(value.replace(",", ""))
    except ValueError:
        return None


def _match(row: dict[str, str], predicate: CsvPredicate) -> bool:
    cell = row.get(predicate.column)
    if cell is None:
        return False
    if predicate.op == "contains":
        return predicate.value in cell
    if predicate.op in {"eq", "ne"}:
        equal = cell == predicate.value
        return equal if predicate.op == "eq" else not equal
    left = _cell_number(cell)
    right = _cell_number(predicate.value)
    if left is None or right is None:
        return False
    if predicate.op == "gt":
        return left > right
    if predicate.op == "lt":
        return left < right
    if predicate.op == "ge":
        return left >= right
    return left <= right


def csv_query_handler(payload: BaseModel, context: ToolContext | None) -> dict[str, Any]:
    data = CsvQueryInput.model_validate(payload.model_dump())
    columns, rows = _read_csv(_workspace(context), data.file_id)
    available = ", ".join(columns) or "(none)"
    if data.group_by and data.group_by not in columns:
        raise ToolError(
            f"unknown group_by column {data.group_by!r}; valid columns: {available}",
            code="tool_error",
        )
    if data.aggregate and data.aggregate.column not in columns and data.aggregate.fn != "count":
        raise ToolError(
            f"unknown aggregate column {data.aggregate.column!r}; valid columns: {available}",
            code="tool_error",
        )
    for item in data.where:
        if item.column not in columns:
            raise ToolError(
                f"unknown filter column {item.column!r}; valid columns: {available}",
                code="tool_error",
            )
    filtered = [row for row in rows if all(_match(row, pred) for pred in data.where)]
    if data.aggregate:
        grouped: dict[str, list[dict[str, str]]] = {}
        if data.group_by:
            for row in filtered:
                grouped.setdefault(row[data.group_by], []).append(row)
        else:
            grouped[""] = filtered
        result_rows: list[dict[str, object]] = []
        for key, group in grouped.items():
            numbers = [
                num
                for num in (_cell_number(row.get(data.aggregate.column, "")) for row in group)
                if num is not None
            ]
            fn = data.aggregate.fn
            if fn == "count":
                value: object = len(group)
            elif fn == "sum":
                value = sum(numbers)
            elif fn == "avg":
                value = (sum(numbers) / len(numbers)) if numbers else None
            elif fn == "min":
                value = min(numbers) if numbers else None
            else:
                value = max(numbers) if numbers else None
            entry: dict[str, object] = {data.aggregate.fn: value}
            if data.group_by:
                entry[data.group_by] = key
            result_rows.append(entry)
        sliced = result_rows[data.offset : data.offset + data.limit]
        truncated = data.offset + len(sliced) < len(result_rows)
        return CsvQueryOutput(file_id=data.file_id, rows=sliced, truncated=truncated).model_dump()
    selected_cols = data.select or columns
    for col in selected_cols:
        if col not in columns:
            raise ToolError(
                f"unknown select column {col!r}; valid columns: {available}",
                code="tool_error",
            )
    projected: list[dict[str, object]] = [
        {col: row[col] for col in selected_cols} for row in filtered
    ]
    sliced = projected[data.offset : data.offset + data.limit]
    truncated = data.offset + len(sliced) < len(projected)
    return CsvQueryOutput(file_id=data.file_id, rows=sliced, truncated=truncated).model_dump()


def _json_path(document: object, path: str) -> object:
    if not path:
        return document
    current: object = document
    for part in path.split("."):
        if not part:
            raise ToolError("invalid json path", code="tool_error")
        match = re.fullmatch(r"([A-Za-z][A-Za-z0-9_]*)(?:\[(\d+)\])?", part)
        if match is None:
            raise ToolError("invalid json path", code="tool_error")
        key, index = match.group(1), match.group(2)
        if not isinstance(current, dict) or key not in current:
            raise ToolError("json path not found", code="tool_error")
        current = current[key]
        if index is not None:
            pos = int(index)
            if not isinstance(current, list) or pos >= len(current):
                raise ToolError("json path not found", code="tool_error")
            current = current[pos]
    return current


def json_query_handler(payload: BaseModel, context: ToolContext | None) -> dict[str, Any]:
    data = JsonQueryInput.model_validate(payload.model_dump())
    workspace = _workspace(context)
    path = resolve_file(workspace, data.file_id)
    try:
        document = json.loads(
            read_regular_file(path, max_bytes=workspace.limits.max_file_bytes).decode("utf-8")
        )
    except json.JSONDecodeError as exc:
        raise ToolError("invalid json", code="tool_error") from exc
    value = _json_path(document, data.path)
    truncated = False
    if isinstance(value, list) and len(value) > data.limit:
        value = value[: data.limit]
        truncated = True
    dumped = json.dumps(value, default=str)
    if len(dumped) > MAX_TEXT:
        truncated = True
        value = dumped[:MAX_TEXT]
    return JsonQueryOutput(file_id=data.file_id, value=value, truncated=truncated).model_dump()


def artifact_write_handler(payload: BaseModel, context: ToolContext | None) -> dict[str, Any]:
    data = ArtifactWriteInput.model_validate(payload.model_dump())
    if context is None or not context.write_allowed:
        raise ToolError("workspace writes are not authorized", code="authorization_error")
    workspace = _workspace(context)
    try:
        record = write_artifact(
            workspace,
            data.relative_path,
            data.content.encode("utf-8"),
            content_type=data.content_type,
        )
    except WorkspaceError as exc:
        raise ToolError(str(exc), code=exc.code) from exc
    return ArtifactWriteOutput(
        artifact_id=record.file_id,
        relative_path=record.relative_path,
        content_type=record.content_type,
        size_bytes=record.size_bytes,
        sha256=record.sha256,
    ).model_dump()
