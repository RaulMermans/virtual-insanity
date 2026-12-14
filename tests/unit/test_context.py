from __future__ import annotations

from virtual_insanity.core.context import compact_observations, pack_model_context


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


def test_pack_keeps_current_browser_page_when_history_is_large() -> None:
    observations = []
    for index in range(12):
        observations.append(
            {
                "tool_id": "browser_observe",
                "ok": True,
                "output": {
                    "title": f"Page {index}",
                    "location": f"/p{index}.html",
                    "generation": index + 1,
                    "values": [str(index)],
                    "text": "n" * 400,
                    "elements": [
                        {
                            "ref": f"el-{index + 1:02d}-001",
                            "name": "Go",
                            "permit": "nav",
                            "href": "/next",
                            "role": "a",
                        }
                    ],
                    "headings": ["H"],
                },
            }
        )
    packed = pack_model_context(observations, max_items=6, max_chars=500)
    assert packed.current_page is not None
    assert packed.current_page["title"] == "Page 11"
    assert packed.current_page["location"] == "/p11.html"
    assert packed.current_page["generation"] == 12
    assert packed.current_page["elements"]
    assert packed.current_page["elements"][0]["ref"] == "el-12-001"
    assert packed.current_page["elements"][0]["actions"]
    compact = compact_observations(observations, max_items=6, max_chars=500)
    titles = [str((item.get("output") or {}).get("title")) for item in compact]
    assert "Page 11" in titles
    assert packed.facts
    assert any(fact.get("source_location") for fact in packed.facts)
    assert any("11" in str(fact.get("values")) for fact in packed.facts)


def test_trajectory_pairs_omit_live_page_elements() -> None:
    observations = [
        {
            "tool_id": "browser_click",
            "ok": True,
            "arguments": {"ref": "el-01-001"},
            "output": {
                "title": "Reports",
                "location": "/reports.html",
                "generation": 2,
                "elements": [{"ref": "el-02-001", "name": "Open", "permit": "nav"}],
                "values": ["INV-1"],
            },
        }
    ]
    packed = pack_model_context(observations, trajectory_pairs=True)
    assert packed.current_page is not None
    assert packed.current_page["elements"]
    assert packed.observations
    output = packed.observations[0].get("output") or {}
    assert "elements" not in output
    assert packed.observations[0]["arguments"]["ref"] == "el-01-001"
    assert packed.trajectory
