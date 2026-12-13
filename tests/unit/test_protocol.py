from __future__ import annotations

import pytest

from virtual_insanity.core.errors import InvalidModelResponseError
from virtual_insanity.models.protocol import (
    completion_from_native_message,
    native_tool_definitions,
)


def test_native_tool_call_translates_to_action_contract() -> None:
    completion = completion_from_native_message(
        {
            "role": "assistant",
            "tool_calls": [
                {
                    "function": {
                        "name": "csv_query",
                        "arguments": {
                            "file_id": "in-001",
                            "aggregate": {"column": "qty", "fn": "sum"},
                        },
                    }
                }
            ],
        },
        model_id="local",
    )
    assert completion.kind == "tool"
    assert completion.tool_id == "csv_query"
    assert completion.arguments["file_id"] == "in-001"


def test_native_finish_tool_does_not_execute() -> None:
    completion = completion_from_native_message(
        {
            "tool_calls": [
                {
                    "function": {
                        "name": "finish",
                        "arguments": {"answer": "42", "unsupported": False},
                    }
                }
            ]
        },
        model_id="local",
    )
    assert completion.kind == "finish"
    assert completion.answer == "42"
    assert completion.tool_id is None


def test_native_string_arguments_are_parsed() -> None:
    completion = completion_from_native_message(
        {
            "tool_calls": [
                {"function": {"name": "calculator", "arguments": '{"expression": "1+1"}'}}
            ]
        },
        model_id="local",
    )
    assert completion.arguments == {"expression": "1+1"}


def test_native_definitions_include_finish_and_never_call_registry() -> None:
    tools = native_tool_definitions(
        [{"tool_id": "calculator", "description": "calc", "input_schema": {"type": "object"}}]
    )
    names = [item["function"]["name"] for item in tools]
    assert names == ["calculator", "finish"]


def test_native_rejects_empty_message() -> None:
    with pytest.raises(InvalidModelResponseError):
        completion_from_native_message({"content": ""}, model_id="local")
