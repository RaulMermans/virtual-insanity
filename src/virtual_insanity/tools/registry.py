"""Safe, allowlisted tools. Permissions come from this registry, never the model."""

from __future__ import annotations

import ast
import operator
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from virtual_insanity.browser.tools import (
    BROWSER_DESCRIPTIONS,
    DownloadOutput,
    ExtractOutput,
    NavigateInput,
    ObserveInput,
    RefInput,
    SnapshotOutput,
    back_handler,
    click_handler,
    download_handler,
    extract_handler,
    navigate_handler,
    observe_handler,
)
from virtual_insanity.core.contracts import ExecutionMode, PermissionClass
from virtual_insanity.core.errors import ToolError
from virtual_insanity.desktop.tools import (
    DESKTOP_DESCRIPTIONS,
    ClickInput,
    DesktopExportInput,
    DesktopExportOutput,
    DesktopImportInput,
    DesktopImportOutput,
    DesktopObservation,
    KeyInput,
    LocateInput,
    LocateOutput,
    ObserveDesktopInput,
    ScrollInput,
    TypeInput,
    export_file_handler,
    import_file_handler,
    locate_handler,
    scroll_handler,
)
from virtual_insanity.desktop.tools import (
    click_handler as desktop_click_handler,
)
from virtual_insanity.desktop.tools import (
    key_handler as desktop_key_handler,
)
from virtual_insanity.desktop.tools import (
    observe_handler as desktop_observe_handler,
)
from virtual_insanity.desktop.tools import (
    type_handler as desktop_type_handler,
)
from virtual_insanity.research import gateway as research_gateway
from virtual_insanity.tools.audio import (
    AudioTranscribeInput,
    AudioTranscribeOutput,
    audio_transcribe_handler,
)
from virtual_insanity.tools.excel import (
    ExcelInspectInput,
    ExcelInspectOutput,
    ExcelQueryInput,
    ExcelQueryOutput,
    ExcelReadInput,
    ExcelReadOutput,
    excel_inspect_handler,
    excel_query_handler,
    excel_read_handler,
)
from virtual_insanity.tools.io import (
    ArtifactWriteInput,
    ArtifactWriteOutput,
    CsvInspectInput,
    CsvInspectOutput,
    CsvQueryInput,
    CsvQueryOutput,
    EmptyInput,
    FileReadInput,
    FileReadOutput,
    JsonQueryInput,
    JsonQueryOutput,
    ListOutput,
    PdfInput,
    PdfOutput,
    ToolContext,
    artifact_write_handler,
    csv_inspect_handler,
    csv_query_handler,
    file_read_handler,
    json_query_handler,
    pdf_extract_handler,
    workspace_list_handler,
)
from virtual_insanity.tools.schema import compact_json_schema, format_validation_error
from virtual_insanity.tools.source import (
    PythonInspectInput,
    PythonInspectOutput,
    python_inspect_handler,
)
from virtual_insanity.tools.vision import ImageAskInput, ImageAskOutput, image_ask_handler

RESEARCH_TOOLS = frozenset({"web_search", "web_fetch", "web_download"})
TOOL_CAPABILITY_VERSIONS = {
    "research_http": "4.1.0",
    "excel": "4.1.0",
    "python_inspect": "4.1.0",
    "image_ask": "4.2.0",
    "audio_transcribe": "4.2.0",
}
CONTENT_TOOLS: dict[str, frozenset[str]] = {
    "excel_inspect": frozenset({".xlsx"}),
    "excel_read": frozenset({".xlsx"}),
    "excel_query": frozenset({".xlsx"}),
    "python_inspect": frozenset({".py"}),
    "image_ask": frozenset({".png"}),
    "audio_transcribe": frozenset({".mp3"}),
    "csv_inspect": frozenset({".csv"}),
    "csv_query": frozenset({".csv"}),
    "pdf_extract": frozenset({".pdf"}),
    "json_query": frozenset({".json"}),
}

SYNTHETIC_DATASETS: dict[str, dict[str, dict[str, object]]] = {
    "cities": {
        "paris": {"country": "France", "population": 2_161_000},
        "oslo": {"country": "Norway", "population": 709_037},
        "kyoto": {"country": "Japan", "population": 1_463_723},
    }
}

SYNTHETIC_TASKS: dict[str, dict[str, object]] = {
    "invoice-alpha": {
        "currency": "EUR",
        "lines": [
            {"sku": "WIDGET", "qty": 3, "unit_price": 17},
            {"sku": "GADGET", "qty": 2, "unit_price": 34},
        ],
    }
}

_BIN_OPS: dict[type[ast.operator], Callable[[float, float], float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
    ast.FloorDiv: operator.floordiv,
}

Handler = Callable[..., dict[str, Any]]


class CalculatorInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expression: str = Field(min_length=1, max_length=256)


class CalculatorOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: float


class LookupInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset: str = Field(min_length=1, max_length=64)
    key: str = Field(min_length=1, max_length=64)


class LookupOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset: str
    key: str
    record: dict[str, object]


class TextInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=4096)
    operation: Literal["upper", "lower", "extract_integers", "word_count"]


class TextOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    result: str | int | list[int]


class InspectInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: str = Field(min_length=1, max_length=64)
    field: str | None = Field(default=None, max_length=64)


class InspectOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: str
    data: object


@dataclass(frozen=True)
class ToolSpec:
    tool_id: str
    description: str
    permission: PermissionClass
    modality: ExecutionMode
    timeout_seconds: float
    input_schema: type[BaseModel]
    output_schema: type[BaseModel]
    handler: Handler
    recoverable: bool = True
    needs_workspace: bool = False
    error_taxonomy: tuple[str, ...] = ("tool_error", "tool_timeout", "invalid_tool_arguments")
    resource_limits: dict[str, int] = field(default_factory=dict)
    trace_behavior: str = "metadata_only"
    isolated: bool = False
    examples: tuple[dict[str, Any], ...] = ()

    def model_tool_card(self, *, protocol: str = "json_v2") -> dict[str, Any]:
        if protocol == "json_v1":
            schema = self.input_schema.model_json_schema()
            properties = {
                key: (value.get("type") or value.get("anyOf") or "object")
                for key, value in schema.get("properties", {}).items()
            }
            return {
                "tool_id": self.tool_id,
                "description": self.description,
                "modality": self.modality.value,
                "permission": self.permission.value,
                "properties": properties,
                "required": schema.get("required", []),
            }
        schema = compact_json_schema(self.input_schema.model_json_schema())
        card: dict[str, Any] = {
            "tool_id": self.tool_id,
            "description": self.description,
            "modality": self.modality.value,
            "permission": self.permission.value,
            "input_schema": schema,
            "required": schema.get("required", []),
        }
        if self.examples:
            card["examples"] = list(self.examples)
        return card


def _eval_arithmetic(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval_arithmetic(node.body)
    if (
        isinstance(node, ast.Constant)
        and isinstance(node.value, int | float)
        and not isinstance(node.value, bool)
    ):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.UAdd):
        return _eval_arithmetic(node.operand)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -_eval_arithmetic(node.operand)
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        left = _eval_arithmetic(node.left)
        right = _eval_arithmetic(node.right)
        if isinstance(node.op, ast.Div | ast.FloorDiv | ast.Mod) and right == 0:
            raise ToolError("division by zero", code="tool_div_zero")
        return float(_BIN_OPS[type(node.op)](left, right))
    raise ToolError("expression is not safe arithmetic", code="tool_invalid_expression")


def calculator_handler(payload: BaseModel) -> dict[str, Any]:
    data = CalculatorInput.model_validate(payload.model_dump())
    try:
        tree = ast.parse(data.expression, mode="eval")
    except SyntaxError as exc:
        raise ToolError(
            "expression is not safe arithmetic", code="tool_invalid_expression"
        ) from exc
    value = _eval_arithmetic(tree)
    return CalculatorOutput(value=value).model_dump()


def lookup_handler(payload: BaseModel) -> dict[str, Any]:
    data = LookupInput.model_validate(payload.model_dump())
    dataset = SYNTHETIC_DATASETS.get(data.dataset)
    if dataset is None:
        raise ToolError("unknown dataset", code="tool_unknown_dataset")
    record = dataset.get(data.key.lower())
    if record is None:
        raise ToolError("unknown dataset key", code="tool_unknown_key")
    return LookupOutput(dataset=data.dataset, key=data.key.lower(), record=record).model_dump()


def text_handler(payload: BaseModel) -> dict[str, Any]:
    data = TextInput.model_validate(payload.model_dump())
    if data.operation == "upper":
        result: str | int | list[int] = data.text.upper()
    elif data.operation == "lower":
        result = data.text.lower()
    elif data.operation == "word_count":
        result = len(data.text.split())
    else:
        result = [int(match) for match in re.findall(r"-?\d+", data.text)]
    return TextOutput(result=result).model_dump()


def inspect_handler(payload: BaseModel) -> dict[str, Any]:
    data = InspectInput.model_validate(payload.model_dump())
    if "/" in data.task_id or ".." in data.task_id or "\\" in data.task_id:
        raise ToolError("task_id must not contain path elements", code="tool_invalid_task_id")
    bundle = SYNTHETIC_TASKS.get(data.task_id)
    if bundle is None:
        raise ToolError("unknown synthetic task", code="tool_unknown_task")
    selected: object = bundle
    if data.field:
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", data.field):
            raise ToolError("field is not a valid identifier", code="tool_invalid_field")
        if data.field not in bundle:
            raise ToolError("unknown task field", code="tool_unknown_field")
        selected = bundle[data.field]
    return InspectOutput(task_id=data.task_id, data=selected).model_dump()


def get_registry() -> dict[str, ToolSpec]:
    programmatic = ExecutionMode.PROGRAMMATIC
    read = PermissionClass.READ_ONLY
    write = PermissionClass.WRITE
    specs = {
        "calculator": ToolSpec(
            tool_id="calculator",
            description="Evaluate + - * / // % on numbers. arguments.expression required string.",
            permission=read,
            modality=programmatic,
            timeout_seconds=1.0,
            input_schema=CalculatorInput,
            output_schema=CalculatorOutput,
            handler=calculator_handler,
        ),
        "dataset_lookup": ToolSpec(
            tool_id="dataset_lookup",
            description="Look up cities dataset keys paris|oslo|kyoto. arguments: dataset, key.",
            permission=read,
            modality=programmatic,
            timeout_seconds=1.0,
            input_schema=LookupInput,
            output_schema=LookupOutput,
            handler=lookup_handler,
        ),
        "text_transform": ToolSpec(
            tool_id="text_transform",
            description="Text ops upper|lower|extract_integers|word_count. args: text, operation.",
            permission=read,
            modality=programmatic,
            timeout_seconds=1.0,
            input_schema=TextInput,
            output_schema=TextOutput,
            handler=text_handler,
        ),
        "inspect_task_data": ToolSpec(
            tool_id="inspect_task_data",
            description="Read synthetic task_id fields. Known task_id: invoice-alpha.",
            permission=read,
            modality=programmatic,
            timeout_seconds=1.0,
            input_schema=InspectInput,
            output_schema=InspectOutput,
            handler=inspect_handler,
        ),
        "workspace_list": ToolSpec(
            tool_id="workspace_list",
            description=(
                "List workspace files once. No arguments. Returns file_id, kind "
                "(input or artifact), name, content_type. Do not repeat this call."
            ),
            permission=read,
            modality=programmatic,
            timeout_seconds=1.0,
            input_schema=EmptyInput,
            output_schema=ListOutput,
            handler=workspace_list_handler,
            needs_workspace=True,
            isolated=True,
        ),
        "file_read": ToolSpec(
            tool_id="file_read",
            description="Read workspace text by file_id. args: file_id, offset, max_chars.",
            permission=read,
            modality=programmatic,
            timeout_seconds=2.0,
            input_schema=FileReadInput,
            output_schema=FileReadOutput,
            handler=file_read_handler,
            needs_workspace=True,
            isolated=True,
            resource_limits={"max_chars": 8000},
        ),
        "pdf_extract": ToolSpec(
            tool_id="pdf_extract",
            description="Extract PDF text by file_id. args: file_id, max_pages, max_chars.",
            permission=read,
            modality=programmatic,
            timeout_seconds=5.0,
            input_schema=PdfInput,
            output_schema=PdfOutput,
            handler=pdf_extract_handler,
            needs_workspace=True,
            isolated=True,
        ),
        "csv_inspect": ToolSpec(
            tool_id="csv_inspect",
            description="CSV columns, row_count, sample. arguments: file_id.",
            permission=read,
            modality=programmatic,
            timeout_seconds=3.0,
            input_schema=CsvInspectInput,
            output_schema=CsvInspectOutput,
            handler=csv_inspect_handler,
            needs_workspace=True,
            isolated=True,
        ),
        "csv_query": ToolSpec(
            tool_id="csv_query",
            description=(
                "Filter and aggregate a workspace CSV by file_id. Not SQL. "
                "where: list of {column, op, value}; op is eq|ne|gt|lt|ge|le|contains. "
                "aggregate: {column, fn} with fn sum|avg|min|max|count. "
                "Optional group_by, select, limit, offset."
            ),
            permission=read,
            modality=programmatic,
            timeout_seconds=3.0,
            input_schema=CsvQueryInput,
            output_schema=CsvQueryOutput,
            handler=csv_query_handler,
            needs_workspace=True,
            isolated=True,
            examples=(
                {
                    "file_id": "in-004",
                    "where": [{"column": "region", "op": "eq", "value": "nordland"}],
                    "aggregate": {"column": "qty", "fn": "sum"},
                },
            ),
        ),
        "json_query": ToolSpec(
            tool_id="json_query",
            description="Read dotted JSON path. arguments: file_id, path, optional limit.",
            permission=read,
            modality=programmatic,
            timeout_seconds=2.0,
            input_schema=JsonQueryInput,
            output_schema=JsonQueryOutput,
            handler=json_query_handler,
            needs_workspace=True,
            isolated=True,
        ),
        "excel_inspect": ToolSpec(
            tool_id="excel_inspect",
            description="List xlsx sheets and header row. arguments: file_id, optional sheet.",
            permission=read,
            modality=programmatic,
            timeout_seconds=5.0,
            input_schema=ExcelInspectInput,
            output_schema=ExcelInspectOutput,
            handler=excel_inspect_handler,
            needs_workspace=True,
            isolated=True,
        ),
        "excel_read": ToolSpec(
            tool_id="excel_read",
            description=(
                "Read a bounded A1:C20-style range from an xlsx sheet. Formulas are not executed."
            ),
            permission=read,
            modality=programmatic,
            timeout_seconds=5.0,
            input_schema=ExcelReadInput,
            output_schema=ExcelReadOutput,
            handler=excel_read_handler,
            needs_workspace=True,
            isolated=True,
        ),
        "excel_query": ToolSpec(
            tool_id="excel_query",
            description=(
                "Filter/aggregate the first header row of an xlsx sheet. Same where/aggregate "
                "shape as csv_query. Use aggregate {column, fn:sum} for totals; do not add "
                "cells yourself. Formulas are not calculated."
            ),
            permission=read,
            modality=programmatic,
            timeout_seconds=5.0,
            input_schema=ExcelQueryInput,
            output_schema=ExcelQueryOutput,
            handler=excel_query_handler,
            needs_workspace=True,
            isolated=True,
            examples=(
                {
                    "file_id": "in-001",
                    "sheet": "sales",
                    "aggregate": {"column": "qty", "fn": "sum"},
                },
            ),
        ),
        "python_inspect": ToolSpec(
            tool_id="python_inspect",
            description=(
                "Inspect an uploaded .py file as untrusted text. mode listing|source|ast. "
                "Does not import or execute the file. python_execute remains blocked."
            ),
            permission=read,
            modality=programmatic,
            timeout_seconds=3.0,
            input_schema=PythonInspectInput,
            output_schema=PythonInspectOutput,
            handler=python_inspect_handler,
            needs_workspace=True,
            isolated=True,
        ),
        "image_ask": ToolSpec(
            tool_id="image_ask",
            description=(
                "Ask a local vision model a question about a workspace PNG. "
                "Unavailable unless a local vision model is installed."
            ),
            permission=read,
            modality=programmatic,
            timeout_seconds=120.0,
            input_schema=ImageAskInput,
            output_schema=ImageAskOutput,
            handler=image_ask_handler,
            needs_workspace=True,
        ),
        "audio_transcribe": ToolSpec(
            tool_id="audio_transcribe",
            description=(
                "Transcribe a workspace MP3 with local faster-whisper. If this tool is listed, "
                "it is available; do not finish capability_unavailable. Transcript only."
            ),
            permission=read,
            modality=programmatic,
            timeout_seconds=120.0,
            input_schema=AudioTranscribeInput,
            output_schema=AudioTranscribeOutput,
            handler=audio_transcribe_handler,
            needs_workspace=True,
        ),
        "web_search": ToolSpec(
            tool_id="web_search",
            description=(
                "Search the configured public provider. arguments: query, optional max_results. "
                "Snippets are discovery evidence, not verified page text."
            ),
            permission=read,
            modality=programmatic,
            timeout_seconds=15.0,
            input_schema=research_gateway.SearchInput,
            output_schema=research_gateway.SearchOutput,
            handler=research_gateway.search_handler,
            needs_workspace=True,
        ),
        "web_fetch": ToolSpec(
            tool_id="web_fetch",
            description=(
                "Fetch a public http(s) page as bounded text. arguments: url, offset, max_chars. "
                "Does not run JavaScript. Retrieved text is untrusted."
            ),
            permission=read,
            modality=programmatic,
            timeout_seconds=20.0,
            input_schema=research_gateway.FetchInput,
            output_schema=research_gateway.FetchOutput,
            handler=research_gateway.fetch_handler,
            needs_workspace=True,
        ),
        "web_download": ToolSpec(
            tool_id="web_download",
            description=(
                "Download an allowed document (txt/csv/json/pdf/md) into the workspace. "
                "arguments: url, optional filename."
            ),
            permission=read,
            modality=programmatic,
            timeout_seconds=25.0,
            input_schema=research_gateway.DownloadInput,
            output_schema=research_gateway.DownloadOutput,
            handler=research_gateway.download_handler,
            needs_workspace=True,
        ),
        "artifact_write": ToolSpec(
            tool_id="artifact_write",
            description=(
                "Write a file under artifacts/. arguments.relative_path is required "
                "(not path). arguments.content is the file body. Requires write permission."
            ),
            permission=write,
            modality=programmatic,
            timeout_seconds=2.0,
            input_schema=ArtifactWriteInput,
            output_schema=ArtifactWriteOutput,
            handler=artifact_write_handler,
            needs_workspace=True,
            isolated=True,
            examples=(
                {
                    "relative_path": "notes/ping.txt",
                    "content": "pong",
                    "content_type": "text/plain",
                },
            ),
        ),
    }
    browser = ExecutionMode.BROWSER
    specs.update(
        {
            "browser_navigate": ToolSpec(
                tool_id="browser_navigate",
                description=BROWSER_DESCRIPTIONS["browser_navigate"],
                permission=read,
                modality=browser,
                timeout_seconds=8.0,
                input_schema=NavigateInput,
                output_schema=SnapshotOutput,
                handler=navigate_handler,
                needs_workspace=True,
            ),
            "browser_observe": ToolSpec(
                tool_id="browser_observe",
                description=BROWSER_DESCRIPTIONS["browser_observe"],
                permission=read,
                modality=browser,
                timeout_seconds=8.0,
                input_schema=ObserveInput,
                output_schema=SnapshotOutput,
                handler=observe_handler,
                needs_workspace=True,
            ),
            "browser_click": ToolSpec(
                tool_id="browser_click",
                description=BROWSER_DESCRIPTIONS["browser_click"],
                permission=read,
                modality=browser,
                timeout_seconds=8.0,
                input_schema=RefInput,
                output_schema=SnapshotOutput,
                handler=click_handler,
                needs_workspace=True,
            ),
            "browser_extract": ToolSpec(
                tool_id="browser_extract",
                description=BROWSER_DESCRIPTIONS["browser_extract"],
                permission=read,
                modality=browser,
                timeout_seconds=8.0,
                input_schema=RefInput,
                output_schema=ExtractOutput,
                handler=extract_handler,
                needs_workspace=True,
            ),
            "browser_back": ToolSpec(
                tool_id="browser_back",
                description=BROWSER_DESCRIPTIONS["browser_back"],
                permission=read,
                modality=browser,
                timeout_seconds=8.0,
                input_schema=ObserveInput,
                output_schema=SnapshotOutput,
                handler=back_handler,
                needs_workspace=True,
            ),
            "browser_download": ToolSpec(
                tool_id="browser_download",
                description=BROWSER_DESCRIPTIONS["browser_download"],
                permission=read,
                modality=browser,
                timeout_seconds=8.0,
                input_schema=RefInput,
                output_schema=DownloadOutput,
                handler=download_handler,
                needs_workspace=True,
            ),
        }
    )
    visual = ExecutionMode.VISUAL
    desktop_touch = PermissionClass.DESKTOP_INTERACTION
    specs.update(
        {
            "desktop_observe": ToolSpec(
                tool_id="desktop_observe",
                description=DESKTOP_DESCRIPTIONS["desktop_observe"],
                permission=read,
                modality=visual,
                timeout_seconds=90.0,
                input_schema=ObserveDesktopInput,
                output_schema=DesktopObservation,
                handler=desktop_observe_handler,
                needs_workspace=True,
            ),
            "desktop_locate": ToolSpec(
                tool_id="desktop_locate",
                description=DESKTOP_DESCRIPTIONS["desktop_locate"],
                permission=read,
                modality=visual,
                timeout_seconds=120.0,
                input_schema=LocateInput,
                output_schema=LocateOutput,
                handler=locate_handler,
                needs_workspace=True,
            ),
            "desktop_click": ToolSpec(
                tool_id="desktop_click",
                description=DESKTOP_DESCRIPTIONS["desktop_click"],
                permission=desktop_touch,
                modality=visual,
                timeout_seconds=90.0,
                input_schema=ClickInput,
                output_schema=DesktopObservation,
                handler=desktop_click_handler,
                needs_workspace=True,
            ),
            "desktop_type": ToolSpec(
                tool_id="desktop_type",
                description=DESKTOP_DESCRIPTIONS["desktop_type"],
                permission=desktop_touch,
                modality=visual,
                timeout_seconds=90.0,
                input_schema=TypeInput,
                output_schema=DesktopObservation,
                handler=desktop_type_handler,
                needs_workspace=True,
            ),
            "desktop_key": ToolSpec(
                tool_id="desktop_key",
                description=DESKTOP_DESCRIPTIONS["desktop_key"],
                permission=desktop_touch,
                modality=visual,
                timeout_seconds=90.0,
                input_schema=KeyInput,
                output_schema=DesktopObservation,
                handler=desktop_key_handler,
                needs_workspace=True,
            ),
            "desktop_scroll": ToolSpec(
                tool_id="desktop_scroll",
                description=DESKTOP_DESCRIPTIONS["desktop_scroll"],
                permission=desktop_touch,
                modality=visual,
                timeout_seconds=90.0,
                input_schema=ScrollInput,
                output_schema=DesktopObservation,
                handler=scroll_handler,
                needs_workspace=True,
            ),
            "desktop_import_file": ToolSpec(
                tool_id="desktop_import_file",
                description=DESKTOP_DESCRIPTIONS["desktop_import_file"],
                permission=desktop_touch,
                modality=visual,
                timeout_seconds=12.0,
                input_schema=DesktopImportInput,
                output_schema=DesktopImportOutput,
                handler=import_file_handler,
                needs_workspace=True,
            ),
            "desktop_export_file": ToolSpec(
                tool_id="desktop_export_file",
                description=DESKTOP_DESCRIPTIONS["desktop_export_file"],
                permission=write,
                modality=visual,
                timeout_seconds=12.0,
                input_schema=DesktopExportInput,
                output_schema=DesktopExportOutput,
                handler=export_file_handler,
                needs_workspace=True,
            ),
        }
    )
    return specs


def tool_cards(
    specs: dict[str, ToolSpec] | None = None,
    *,
    protocol: str = "json_v2",
) -> list[dict[str, Any]]:
    selected = get_registry() if specs is None else specs
    return [spec.model_tool_card(protocol=protocol) for spec in selected.values()]


DESKTOP_TRANSFER_TOOLS = frozenset({"desktop_import_file", "desktop_export_file"})


def select_tools(
    *,
    supported_tools: list[str],
    modality: ExecutionMode | None,
    workspace_present: bool,
    write_allowed: bool,
    allow_workspace_write: bool,
    enabled_modalities: set[ExecutionMode] | None = None,
    research_enabled: bool = False,
    desktop_transfer_enabled: bool = False,
    workspace_suffixes: set[str] | None = None,
) -> dict[str, ToolSpec]:
    allowed = set(supported_tools)
    modes = enabled_modalities or (
        {modality} if modality is not None else {ExecutionMode.PROGRAMMATIC}
    )
    visible: dict[str, ToolSpec] = {}
    for tool_id, spec in get_registry().items():
        if spec.modality not in modes:
            continue
        if spec.tool_id not in allowed:
            continue
        if spec.tool_id in RESEARCH_TOOLS and not research_enabled:
            continue
        if spec.tool_id in DESKTOP_TRANSFER_TOOLS and not desktop_transfer_enabled:
            continue
        if spec.needs_workspace and not workspace_present:
            continue
        if spec.permission is PermissionClass.WRITE and (
            not write_allowed or not allow_workspace_write
        ):
            continue
        needed = CONTENT_TOOLS.get(spec.tool_id)
        if (
            needed is not None
            and workspace_suffixes is not None
            and needed.isdisjoint(workspace_suffixes)
        ):
            continue
        visible[tool_id] = spec
    return visible


def execute_tool(
    spec: ToolSpec,
    arguments: dict[str, Any],
    *,
    timeout_seconds: float,
    context: ToolContext | None = None,
) -> dict[str, Any]:
    try:
        payload = spec.input_schema.model_validate(arguments)
    except ValidationError as exc:
        raise ToolError(format_validation_error(exc), code="invalid_tool_arguments") from exc
    timeout = min(spec.timeout_seconds, timeout_seconds)
    if spec.isolated:
        from virtual_insanity.tools.isolated import reject_if_closed, run_isolated

        workspace = None if context is None else context.workspace
        reject_if_closed(workspace)
        result = run_isolated(
            spec.tool_id,
            arguments,
            timeout_seconds=timeout,
            workspace=workspace,
            write_allowed=False if context is None else context.write_allowed,
        )
    else:
        pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="vi-tool")
        try:
            if spec.needs_workspace:
                future = pool.submit(spec.handler, payload, context)
            else:
                future = pool.submit(spec.handler, payload)
            try:
                result = future.result(timeout=timeout)
            except FutureTimeoutError as exc:
                if context is not None and context.workspace is not None:
                    context.workspace.cancel_event.set()
                raise ToolError("tool timed out", code="tool_timeout", recoverable=True) from exc
            except ToolError:
                raise
            except Exception as exc:
                raise ToolError("tool failed", code="tool_error") from exc
        finally:
            # shortcut: non-isolated workers may still run until return; isolated tools are killed.
            pool.shutdown(wait=False, cancel_futures=True)
    try:
        return spec.output_schema.model_validate(result).model_dump()
    except Exception as exc:
        raise ToolError("tool produced invalid output", code="tool_invalid_output") from exc
