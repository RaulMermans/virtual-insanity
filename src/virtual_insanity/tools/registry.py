"""Safe, allowlisted tools. Permissions come from this registry, never the model."""

from __future__ import annotations

import ast
import operator
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from virtual_insanity.core.contracts import ExecutionMode, PermissionClass
from virtual_insanity.core.errors import ToolError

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
    handler: Callable[[BaseModel], dict[str, Any]]
    recoverable: bool = True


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
    return {
        "calculator": ToolSpec(
            tool_id="calculator",
            description="Evaluate a deterministic arithmetic expression.",
            permission=PermissionClass.READ_ONLY,
            modality=ExecutionMode.PROGRAMMATIC,
            timeout_seconds=1.0,
            input_schema=CalculatorInput,
            output_schema=CalculatorOutput,
            handler=calculator_handler,
        ),
        "dataset_lookup": ToolSpec(
            tool_id="dataset_lookup",
            description="Look up a record in the synthetic cities dataset.",
            permission=PermissionClass.READ_ONLY,
            modality=ExecutionMode.PROGRAMMATIC,
            timeout_seconds=1.0,
            input_schema=LookupInput,
            output_schema=LookupOutput,
            handler=lookup_handler,
        ),
        "text_transform": ToolSpec(
            tool_id="text_transform",
            description="Transform or extract from a short text string.",
            permission=PermissionClass.READ_ONLY,
            modality=ExecutionMode.PROGRAMMATIC,
            timeout_seconds=1.0,
            input_schema=TextInput,
            output_schema=TextOutput,
            handler=text_handler,
        ),
        "inspect_task_data": ToolSpec(
            tool_id="inspect_task_data",
            description="Read explicitly provided synthetic task data.",
            permission=PermissionClass.READ_ONLY,
            modality=ExecutionMode.PROGRAMMATIC,
            timeout_seconds=1.0,
            input_schema=InspectInput,
            output_schema=InspectOutput,
            handler=inspect_handler,
        ),
    }


def execute_tool(
    spec: ToolSpec, arguments: dict[str, Any], *, timeout_seconds: float
) -> dict[str, Any]:
    try:
        payload = spec.input_schema.model_validate(arguments)
    except Exception as exc:
        raise ToolError("invalid tool arguments", code="invalid_tool_arguments") from exc
    timeout = min(spec.timeout_seconds, timeout_seconds)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(spec.handler, payload)
        try:
            result = future.result(timeout=timeout)
        except FutureTimeoutError as exc:
            raise ToolError("tool timed out", code="tool_timeout", recoverable=True) from exc
    try:
        return spec.output_schema.model_validate(result).model_dump()
    except Exception as exc:
        raise ToolError("tool produced invalid output", code="tool_invalid_output") from exc
