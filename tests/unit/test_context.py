from __future__ import annotations

from virtual_insanity.core.context import compact_observations


def test_compact_observations_keep_scalars_when_large() -> None:
    observations = [
        {
            "tool_id": "csv_query",
            "ok": True,
            "output": {
                "file_id": "in-001",
                "sum": 445.0,
                "rows": [{"year": "2024", "sum": 445.0}],
                "content": "x" * 8000,
            },
            "arguments": {"file_id": "in-001", "aggregate": {"column": "revenue", "fn": "sum"}},
        }
    ]
    compact = compact_observations(observations, max_items=4, max_chars=200)
    assert compact[0]["tool_id"] == "csv_query"
    output = compact[0]["output"]
    assert output["file_id"] == "in-001"
    assert output["sum"] == 445.0
    assert compact[0]["arguments"]["file_id"] == "in-001"
    assert compact[0].get("truncated") is True


def test_compact_observations_keep_validation_errors() -> None:
    compact = compact_observations(
        [
            {
                "tool_id": "artifact_write",
                "ok": False,
                "error_class": "invalid_tool_arguments",
                "error": "invalid tool arguments: relative_path: Field required",
                "arguments": {"path": "hello.txt", "content": "ok"},
            }
        ]
    )
    assert compact[0]["error_class"] == "invalid_tool_arguments"
    assert "relative_path" in str(compact[0]["error"])
    assert compact[0]["arguments"]["path"] == "hello.txt"
