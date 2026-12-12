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
        }
    ]
    compact = compact_observations(observations, max_items=4, max_chars=200)
    assert compact[0]["tool_id"] == "csv_query"
    output = compact[0]["output"]
    assert output["file_id"] == "in-001"
    assert output["sum"] == 445.0
    assert compact[0].get("truncated") is True
