"""Read-only Excel inspection. Formulas are not executed."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from virtual_insanity.core.errors import ToolError
from virtual_insanity.tools.io import (
    CsvPredicate,
    ToolContext,
    _match,
)
from virtual_insanity.workspace import FORMAT_LIMITS, read_regular_file, resolve_file

MAX_SHEETS = 32
MAX_ROWS = 10_000
MAX_COLS = 128
MAX_RANGE_CELLS = 2_000
COL_REF = re.compile(r"^([A-Z]{1,3})(\d{1,7})$")


class ExcelInspectInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str = Field(min_length=1, max_length=32)
    sheet: str | None = Field(default=None, max_length=64)


class ExcelInspectOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str
    sheets: list[str]
    sheet: str | None = None
    max_row: int | None = None
    max_column: int | None = None
    headers: list[str] = Field(default_factory=list)
    note: str = "formulas are not executed; values are stored cell contents"


class ExcelReadInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str = Field(min_length=1, max_length=32)
    sheet: str = Field(min_length=1, max_length=64)
    range: str = Field(min_length=2, max_length=32)


class ExcelReadOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str
    sheet: str
    cells: list[dict[str, object]]
    truncated: bool
    note: str = "formula expressions are returned as text; they are not calculated"


class ExcelQueryInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str = Field(min_length=1, max_length=32)
    sheet: str = Field(min_length=1, max_length=64)
    select: list[str] | None = None
    where: list[CsvPredicate] = Field(default_factory=list)
    aggregate: dict[str, str] | None = None
    group_by: str | None = None
    limit: int = Field(default=20, ge=1, le=100)
    offset: int = Field(default=0, ge=0)


class ExcelQueryOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str
    sheet: str
    rows: list[dict[str, object]]
    truncated: bool


def _workspace(context: ToolContext | None) -> Any:
    if context is None or context.workspace is None:
        raise ToolError("workspace is required", code="workspace_error")
    return context.workspace


def _require_xlsx(context: ToolContext | None, file_id: str) -> tuple[Any, bytes]:
    workspace = _workspace(context)
    record = workspace.files.get(file_id)
    if record is None:
        raise ToolError("unknown file id", code="workspace_path_rejected")
    if not str(record.name).lower().endswith(".xlsx"):
        raise ToolError("file is not an xlsx workbook", code="tool_error")
    path = resolve_file(workspace, file_id)
    data = read_regular_file(path, max_bytes=FORMAT_LIMITS[".xlsx"])
    return workspace, data


def _load(data: bytes) -> Any:
    try:
        from openpyxl import load_workbook  # type: ignore[import-untyped]
    except ImportError as exc:
        raise ToolError("openpyxl is not installed", code="capability_unavailable") from exc
    try:
        return load_workbook(
            filename=__import__("io").BytesIO(data), read_only=True, data_only=False
        )
    except Exception as exc:
        raise ToolError("workbook could not be parsed", code="tool_error") from exc


def _col_index(label: str) -> int:
    total = 0
    for char in label:
        if not ("A" <= char <= "Z"):
            raise ToolError("invalid cell range", code="tool_error")
        total = total * 26 + (ord(char) - 64)
    return total


def _parse_a1(token: str) -> tuple[int, int]:
    match = COL_REF.fullmatch(token.upper())
    if match is None:
        raise ToolError("invalid cell range", code="tool_error")
    return int(match.group(2)), _col_index(match.group(1))


def _parse_range(spec: str) -> tuple[int, int, int, int]:
    parts = spec.replace(" ", "").upper().split(":")
    if len(parts) == 1:
        row, col = _parse_a1(parts[0])
        return row, col, row, col
    if len(parts) != 2:
        raise ToolError("invalid cell range", code="tool_error")
    r1, c1 = _parse_a1(parts[0])
    r2, c2 = _parse_a1(parts[1])
    return min(r1, r2), min(c1, c2), max(r1, r2), max(c1, c2)


def _cell_payload(cell: Any) -> dict[str, object]:
    value = cell.value
    kind = "empty" if value is None else "value"
    formula = None
    if isinstance(value, str) and value.startswith("="):
        kind = "formula"
        formula = value
        value = None
    return {
        "row": cell.row,
        "column": cell.column,
        "kind": kind,
        "value": value,
        "formula": formula,
    }


def excel_inspect_handler(payload: BaseModel, context: ToolContext | None = None) -> dict[str, Any]:
    data = ExcelInspectInput.model_validate(payload.model_dump())
    _, blob = _require_xlsx(context, data.file_id)
    book = _load(blob)
    names = list(book.sheetnames[:MAX_SHEETS])
    if len(book.sheetnames) > MAX_SHEETS:
        raise ToolError("workbook has too many sheets", code="workspace_limit")
    selected = data.sheet or (names[0] if names else None)
    max_row = None
    max_column = None
    headers: list[str] = []
    if selected:
        if selected not in book.sheetnames:
            raise ToolError("unknown worksheet", code="tool_error")
        sheet = book[selected]
        max_row = min(int(sheet.max_row or 0), MAX_ROWS)
        max_column = min(int(sheet.max_column or 0), MAX_COLS)
        header_row = next(sheet.iter_rows(min_row=1, max_row=1, max_col=max_column or 1), ())
        for cell in header_row:
            headers.append("" if cell.value is None else str(cell.value)[:128])
    book.close()
    return ExcelInspectOutput(
        file_id=data.file_id,
        sheets=names,
        sheet=selected,
        max_row=max_row,
        max_column=max_column,
        headers=headers,
    ).model_dump()


def excel_read_handler(payload: BaseModel, context: ToolContext | None = None) -> dict[str, Any]:
    data = ExcelReadInput.model_validate(payload.model_dump())
    _, blob = _require_xlsx(context, data.file_id)
    book = _load(blob)
    if data.sheet not in book.sheetnames:
        book.close()
        raise ToolError("unknown worksheet", code="tool_error")
    r1, c1, r2, c2 = _parse_range(data.range)
    cells_count = (r2 - r1 + 1) * (c2 - c1 + 1)
    if cells_count > MAX_RANGE_CELLS:
        book.close()
        raise ToolError("range exceeds cell limit", code="workspace_limit")
    sheet = book[data.sheet]
    rows: list[dict[str, object]] = []
    truncated = False
    for row in sheet.iter_rows(min_row=r1, max_row=r2, min_col=c1, max_col=c2):
        for cell in row:
            rows.append(_cell_payload(cell))
            if len(rows) >= MAX_RANGE_CELLS:
                truncated = True
                break
        if truncated:
            break
    book.close()
    return ExcelReadOutput(
        file_id=data.file_id, sheet=data.sheet, cells=rows, truncated=truncated
    ).model_dump()


def excel_query_handler(payload: BaseModel, context: ToolContext | None = None) -> dict[str, Any]:
    from virtual_insanity.tools.io import _cell_number

    data = ExcelQueryInput.model_validate(payload.model_dump())
    _, blob = _require_xlsx(context, data.file_id)
    book = _load(blob)
    if data.sheet not in book.sheetnames:
        book.close()
        raise ToolError("unknown worksheet", code="tool_error")
    sheet = book[data.sheet]
    header_cells = list(next(sheet.iter_rows(min_row=1, max_row=1, max_col=MAX_COLS)))
    columns = ["" if cell.value is None else str(cell.value) for cell in header_cells]
    if not any(columns):
        book.close()
        raise ToolError("worksheet has no header row", code="tool_error")
    table: list[dict[str, str]] = []
    for row in sheet.iter_rows(min_row=2, max_row=MAX_ROWS, max_col=len(columns)):
        record_row = {
            columns[index]: "" if cell.value is None else str(cell.value)
            for index, cell in enumerate(row)
            if index < len(columns) and columns[index]
        }
        table.append(record_row)
        if len(table) >= MAX_ROWS:
            break
    book.close()
    valid_cols = [name for name in columns if name]
    available = ", ".join(valid_cols)
    if data.group_by and data.group_by not in valid_cols:
        raise ToolError(f"unknown group_by column {data.group_by!r}; valid columns: {available}")
    agg = data.aggregate
    if agg and agg.get("column") not in valid_cols and agg.get("fn") != "count":
        raise ToolError(f"unknown aggregate column {agg.get('column')!r}")
    for item in data.where:
        if item.column not in valid_cols:
            raise ToolError(f"unknown filter column {item.column!r}")
    filtered = [row for row in table if all(_match(row, pred) for pred in data.where)]
    if agg:
        fn = str(agg.get("fn") or "")
        column = str(agg.get("column") or "")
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
                for num in (_cell_number(row.get(column, "")) for row in group)
                if num is not None
            ]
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
            agg_row: dict[str, object] = {fn: value}
            if data.group_by:
                agg_row[data.group_by] = key
            result_rows.append(agg_row)
        sliced = result_rows[data.offset : data.offset + data.limit]
        truncated = data.offset + len(sliced) < len(result_rows)
        return ExcelQueryOutput(
            file_id=data.file_id, sheet=data.sheet, rows=sliced, truncated=truncated
        ).model_dump()
    selected = data.select or valid_cols
    for col in selected:
        if col not in valid_cols:
            raise ToolError(f"unknown select column {col!r}; valid columns: {available}")
    projected: list[dict[str, object]] = [
        {col: row.get(col, "") for col in selected} for row in filtered
    ]
    sliced_rows = projected[data.offset : data.offset + data.limit]
    return ExcelQueryOutput(
        file_id=data.file_id,
        sheet=data.sheet,
        rows=sliced_rows,
        truncated=data.offset + len(sliced_rows) < len(projected),
    ).model_dump()
