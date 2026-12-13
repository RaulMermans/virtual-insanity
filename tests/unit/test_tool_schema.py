from __future__ import annotations

import pytest

from virtual_insanity.core.errors import ToolError
from virtual_insanity.tools.registry import execute_tool, get_registry, tool_cards
from virtual_insanity.tools.schema import compact_json_schema


def test_csv_query_card_keeps_enums_and_nested_fields() -> None:
    card = get_registry()["csv_query"].model_tool_card(protocol="json_v2")
    schema = card["input_schema"]
    assert "where" in schema["properties"]
    where_items = schema["properties"]["where"]["items"]
    assert where_items["properties"]["op"]["enum"] == [
        "eq",
        "ne",
        "gt",
        "lt",
        "ge",
        "le",
        "contains",
    ]
    aggregate = schema["properties"]["aggregate"]
    nested = aggregate.get("anyOf") or [aggregate]
    fn_enum = None
    for option in nested:
        if isinstance(option, dict) and "properties" in option:
            fn_enum = option["properties"]["fn"]["enum"]
    assert fn_enum == ["sum", "avg", "min", "max", "count"]
    assert "$ref" not in str(schema)
    assert card["examples"]


def test_v1_card_still_drops_nested_schema() -> None:
    card = get_registry()["csv_query"].model_tool_card(protocol="json_v1")
    assert "properties" in card
    assert "input_schema" not in card
    assert card["properties"]["where"] in {"array", "object"} or isinstance(
        card["properties"]["where"], list
    )


def test_artifact_write_schema_uses_relative_path() -> None:
    card = get_registry()["artifact_write"].model_tool_card()
    assert "relative_path" in card["input_schema"]["properties"]
    assert "path" not in card["input_schema"]["properties"]
    assert "relative_path" in card["description"]
    assert "args: path" not in card["description"]


def test_compact_schema_resolves_defs() -> None:
    schema = {
        "title": "X",
        "properties": {"pred": {"$ref": "#/$defs/Pred"}},
        "$defs": {"Pred": {"type": "object", "properties": {"op": {"enum": ["eq"]}}}},
    }
    compact = compact_json_schema(schema)
    assert compact["properties"]["pred"]["properties"]["op"]["enum"] == ["eq"]
    assert "title" not in compact


def test_invalid_csv_arguments_name_field_and_enum() -> None:
    spec = get_registry()["csv_query"]
    with pytest.raises(ToolError, match="where") as exc:
        execute_tool(
            spec,
            {"file_id": "in-001", "where": [{"column": "year", "op": "equals", "value": "2024"}]},
            timeout_seconds=1,
        )
    assert "invalid tool arguments" in str(exc.value)
    assert "eq" in str(exc.value)


def test_tool_cards_protocol_switch() -> None:
    v1 = tool_cards(protocol="json_v1")
    v2 = tool_cards(protocol="json_v2")
    csv_v1 = next(item for item in v1 if item["tool_id"] == "csv_query")
    csv_v2 = next(item for item in v2 if item["tool_id"] == "csv_query")
    assert "input_schema" not in csv_v1
    assert "enum" in str(csv_v2["input_schema"])
