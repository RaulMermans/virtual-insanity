from __future__ import annotations

from pathlib import Path

from virtual_insanity.pdfutil import minimal_pdf_bytes
from virtual_insanity.tools.io import ToolContext
from virtual_insanity.tools.registry import execute_tool, get_registry
from virtual_insanity.workspace import create_workspace


def test_csv_json_pdf_and_artifact(tmp_path: Path) -> None:
    csv_path = tmp_path / "sales.csv"
    csv_path.write_text("year,segment,revenue\n2024,Software,280\n", encoding="utf-8")
    json_path = tmp_path / "notes.json"
    json_path.write_text('{"company":"Acme"}', encoding="utf-8")
    pdf_path = tmp_path / "memo.pdf"
    pdf_path.write_bytes(minimal_pdf_bytes("Software led 2024 revenue"))
    workspace = create_workspace(
        "toolio01",
        tmp_path / "data",
        [str(csv_path), str(json_path), str(pdf_path)],
    )
    ctx = ToolContext(workspace, write_allowed=True)
    registry = get_registry()
    listed = execute_tool(registry["workspace_list"], {}, timeout_seconds=1, context=ctx)
    assert len(listed["files"]) == 3
    inspected = execute_tool(
        registry["csv_inspect"], {"file_id": "in-001"}, timeout_seconds=1, context=ctx
    )
    assert inspected["row_count"] == 1
    queried = execute_tool(
        registry["csv_query"],
        {"file_id": "in-001", "aggregate": {"column": "revenue", "fn": "sum"}},
        timeout_seconds=1,
        context=ctx,
    )
    assert queried["rows"][0]["sum"] == 280.0
    company = execute_tool(
        registry["json_query"],
        {"file_id": "in-002", "path": "company"},
        timeout_seconds=1,
        context=ctx,
    )
    assert company["value"] == "Acme"
    pdf = execute_tool(
        registry["pdf_extract"], {"file_id": "in-003"}, timeout_seconds=2, context=ctx
    )
    assert "Software" in pdf["text"]
    written = execute_tool(
        registry["artifact_write"],
        {
            "relative_path": "out.json",
            "content": '{"ok":true}',
            "content_type": "application/json",
        },
        timeout_seconds=1,
        context=ctx,
    )
    assert written["artifact_id"].startswith("out-")
    assert (workspace.artifacts_dir / "out.json").is_file()
