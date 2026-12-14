"""Inspect untrusted Python source. Never import or execute it."""

from __future__ import annotations

import ast
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from virtual_insanity.core.errors import ToolError
from virtual_insanity.tools.io import ToolContext
from virtual_insanity.workspace import FORMAT_LIMITS, read_regular_file, resolve_file

MAX_SOURCE_CHARS = 8_000


class PythonInspectInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str = Field(min_length=1, max_length=32)
    mode: Literal["listing", "source", "ast"] = "ast"
    max_chars: int = Field(default=4_000, ge=32, le=MAX_SOURCE_CHARS)


class PythonInspectOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str
    mode: str
    text: str | None = None
    imports: list[str] = Field(default_factory=list)
    functions: list[str] = Field(default_factory=list)
    classes: list[str] = Field(default_factory=list)
    truncated: bool = False
    executed: Literal[False] = False
    note: str = "source is untrusted text; python_execute remains blocked"


def python_inspect_handler(
    payload: BaseModel, context: ToolContext | None = None
) -> dict[str, Any]:
    data = PythonInspectInput.model_validate(payload.model_dump())
    if context is None or context.workspace is None:
        raise ToolError("workspace is required", code="workspace_error")
    record = context.workspace.files.get(data.file_id)
    if record is None:
        raise ToolError("unknown file id", code="workspace_path_rejected")
    if not str(record.name).lower().endswith(".py"):
        raise ToolError("file is not python source", code="tool_error")
    path = resolve_file(context.workspace, data.file_id)
    raw = read_regular_file(path, max_bytes=FORMAT_LIMITS[".py"])
    text = raw.decode("utf-8")
    truncated = len(text) > data.max_chars
    sliced = text[: data.max_chars]
    if data.mode in {"listing", "source"}:
        return PythonInspectOutput(
            file_id=data.file_id,
            mode=data.mode,
            text=sliced,
            truncated=truncated,
        ).model_dump()
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        raise ToolError(f"python source could not be parsed: {exc.msg}", code="tool_error") from exc
    imports: list[str] = []
    functions: list[str] = []
    classes: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            imports.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            imports.append(module)
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            functions.append(node.name)
        elif isinstance(node, ast.ClassDef):
            classes.append(node.name)
    return PythonInspectOutput(
        file_id=data.file_id,
        mode="ast",
        imports=imports[:64],
        functions=functions[:64],
        classes=classes[:64],
        truncated=False,
    ).model_dump()
