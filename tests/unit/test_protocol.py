from __future__ import annotations

import pytest

from virtual_insanity.core.errors import InvalidModelResponseError
from virtual_insanity.models.protocol import (
    completion_from_native_message,
    native_messages,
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


def test_native_finish_requires_disposition() -> None:
    completion = completion_from_native_message(
        {
            "tool_calls": [
                {
                    "function": {
                        "name": "finish",
                        "arguments": {
                            "answer": "42",
                            "disposition": "answer_produced",
                        },
                    }
                }
            ]
        },
        model_id="local",
    )
    assert completion.kind == "finish"
    assert completion.answer == "42"
    assert completion.disposition == "answer_produced"
    assert completion.tool_id is None


def test_native_finish_without_disposition_is_invalid() -> None:
    with pytest.raises(InvalidModelResponseError):
        completion_from_native_message(
            {"tool_calls": [{"function": {"name": "finish", "arguments": {"answer": "ok"}}}]},
            model_id="local",
        )


def test_native_freeform_content_is_not_finish() -> None:
    with pytest.raises(InvalidModelResponseError):
        completion_from_native_message(
            {"content": "I opened a browser and clicked the result."},
            model_id="local",
        )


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
    finish = tools[-1]["function"]["parameters"]
    assert "disposition" in finish["properties"]
    assert "disposition" in finish["required"]


def test_native_messages_keep_current_page_separate() -> None:
    messages = native_messages(
        system="sys",
        objective="read title",
        observations=[{"tool_id": "browser_click", "ok": True, "output": {"title": "old"}}],
        last_error_class=None,
        last_error_detail=None,
        remaining={"capabilities": {"browser_enabled": True, "public_internet": False}},
        working_state=None,
        current_page={"title": "Fixture Home", "location": "/index.html", "generation": 1},
        retained_facts=[{"source_location": "/region-north.html", "values": ["12"]}],
    )
    user = messages[1]["content"]
    assert "CURRENT_PAGE" in user
    assert "Fixture Home" in user
    assert "RETAINED_FACTS" in user
    assert "/region-north.html" in user
    assert "public_internet" in user


def test_native_messages_include_output_contract() -> None:
    messages = native_messages(
        system="sys",
        objective="sum the csv",
        observations=[],
        last_error_class=None,
        last_error_detail=None,
        remaining=None,
        working_state=None,
        output_contract="finish.answer must be a single number with no extra words.",
    )
    assert "Output contract:" in messages[1]["content"]
    assert "350" not in messages[1]["content"]


def test_a_closing_reminder_is_its_own_message_and_only_when_given() -> None:
    def build(closing: str | None) -> list[dict[str, object]]:
        return native_messages(
            system="sys",
            objective="press Refresh",
            observations=[{"tool_id": "host_click", "ok": True, "output": {"changed": False}}],
            last_error_class=None,
            last_error_detail=None,
            remaining=None,
            working_state=None,
            closing=closing,
        )

    assert build("call finish")[-1] == {"role": "user", "content": "call finish"}
    assert build("call finish")[:-1] == build(None)


def test_native_rejects_empty_message() -> None:
    with pytest.raises(InvalidModelResponseError):
        completion_from_native_message({"content": ""}, model_id="local")
