from __future__ import annotations

import pytest

from virtual_insanity.core.errors import ToolError
from virtual_insanity.tools.registry import execute_tool, get_registry


def test_calculator_arithmetic() -> None:
    spec = get_registry()["calculator"]
    result = execute_tool(spec, {"expression": "17 * 34"}, timeout_seconds=1.0)
    assert result["value"] == 578.0


def test_calculator_rejects_calls() -> None:
    spec = get_registry()["calculator"]
    with pytest.raises(ToolError, match="arithmetic"):
        execute_tool(spec, {"expression": "__import__('os').system('true')"}, timeout_seconds=1.0)


def test_lookup_and_text_and_inspect() -> None:
    registry = get_registry()
    city = execute_tool(
        registry["dataset_lookup"],
        {"dataset": "cities", "key": "paris"},
        timeout_seconds=1,
    )
    assert city["record"]["country"] == "France"
    text = execute_tool(
        registry["text_transform"],
        {"text": "Ab 12 cd 34", "operation": "extract_integers"},
        timeout_seconds=1,
    )
    assert text["result"] == [12, 34]
    task = execute_tool(
        registry["inspect_task_data"],
        {"task_id": "invoice-alpha", "field": "currency"},
        timeout_seconds=1,
    )
    assert task["data"] == "EUR"


def test_inspect_rejects_path_task_id() -> None:
    spec = get_registry()["inspect_task_data"]
    with pytest.raises(ToolError):
        execute_tool(spec, {"task_id": "../secrets"}, timeout_seconds=1)
