from __future__ import annotations

from pathlib import Path

import pytest

from virtual_insanity.core.errors import WorkspaceError
from virtual_insanity.tools.io import ToolContext
from virtual_insanity.tools.registry import execute_tool, get_registry, select_tools
from virtual_insanity.workspace import WorkspaceLimits, create_workspace, ingest_download

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000a49444154789c63000100000500010d0a2db40000000049454e44ae426082"
)


def test_png_mp3_py_xlsx_ingest(tmp_path: Path) -> None:
    workspace = create_workspace("attach01", tmp_path / "data", [], limits=WorkspaceLimits())
    ingest_download(workspace, filename="dot.png", data=PNG, content_type="image/png")
    ingest_download(
        workspace,
        filename="clip.mp3",
        data=b"ID3" + b"\x00" * 16 + b"\xff\xfb" + b"\x00" * 32,
        content_type="audio/mpeg",
    )
    ingest_download(
        workspace,
        filename="mod.py",
        data=b"def add(a, b):\n    return a + b\n",
        content_type="text/x-python",
    )
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "sales"
    sheet["A1"] = "sku"
    sheet["B1"] = "qty"
    sheet["A2"] = "widget"
    sheet["B2"] = 3
    blob_path = tmp_path / "sales.xlsx"
    book.save(blob_path)
    ingest_download(
        workspace,
        filename="sales.xlsx",
        data=blob_path.read_bytes(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    assert {item.name for item in workspace.files.values()} == {
        "dot.png",
        "clip.mp3",
        "mod.py",
        "sales.xlsx",
    }


def test_truncated_style_oversize_mp3_rejected(tmp_path: Path) -> None:
    workspace = create_workspace(
        "attach02",
        tmp_path / "data",
        [],
        limits=WorkspaceLimits(max_file_bytes=64),
    )
    with pytest.raises(WorkspaceError, match="size"):
        ingest_download(
            workspace,
            filename="clip.mp3",
            data=b"ID3" + b"\x00" * 200,
            content_type="audio/mpeg",
        )


def test_excel_and_python_tools(tmp_path: Path) -> None:
    from openpyxl import Workbook

    workspace = create_workspace("attach03", tmp_path / "data", [])
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "sales"
    sheet["A1"] = "region"
    sheet["B1"] = "qty"
    sheet["A2"] = "north"
    sheet["B2"] = 4
    sheet["A3"] = "south"
    sheet["B3"] = 6
    sheet["C1"] = "formula"
    sheet["C2"] = "=B2*2"
    path = tmp_path / "sales.xlsx"
    book.save(path)
    ingest_download(
        workspace,
        filename="sales.xlsx",
        data=path.read_bytes(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    py_path = tmp_path / "mod.py"
    py_path.write_text("import os\n\ndef boom():\n    os.system('true')\n", encoding="utf-8")
    ingest_download(
        workspace,
        filename="mod.py",
        data=py_path.read_bytes(),
        content_type="text/x-python",
    )
    context = ToolContext(workspace, write_allowed=False)
    registry = get_registry()
    inspected = execute_tool(
        registry["excel_inspect"],
        {"file_id": "in-001"},
        timeout_seconds=5,
        context=context,
    )
    assert "sales" in inspected["sheets"]
    queried = execute_tool(
        registry["excel_query"],
        {"file_id": "in-001", "sheet": "sales", "aggregate": {"column": "qty", "fn": "sum"}},
        timeout_seconds=5,
        context=context,
    )
    assert queried["rows"][0]["sum"] == 10.0
    ranged = execute_tool(
        registry["excel_read"],
        {"file_id": "in-001", "sheet": "sales", "range": "C2:C2"},
        timeout_seconds=5,
        context=context,
    )
    assert ranged["cells"][0]["kind"] == "formula"
    source = execute_tool(
        registry["python_inspect"],
        {"file_id": "in-002", "mode": "ast"},
        timeout_seconds=3,
        context=context,
    )
    assert source["executed"] is False
    assert "os" in source["imports"]
    assert "boom" in source["functions"]


def test_excel_query_sum_follows_sheet_values(tmp_path: Path) -> None:
    from openpyxl import Workbook

    values = (2, 9, 13)
    workspace = create_workspace("attach-qty", tmp_path / "data", [])
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "sales"
    sheet["A1"] = "sku"
    sheet["B1"] = "qty"
    for index, qty in enumerate(values, start=2):
        sheet[f"A{index}"] = f"row{index}"
        sheet[f"B{index}"] = qty
    path = tmp_path / "sales.xlsx"
    book.save(path)
    ingest_download(
        workspace,
        filename="sales.xlsx",
        data=path.read_bytes(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    queried = execute_tool(
        get_registry()["excel_query"],
        {"file_id": "in-001", "sheet": "sales", "aggregate": {"column": "qty", "fn": "sum"}},
        timeout_seconds=5,
        context=ToolContext(workspace, write_allowed=False),
    )
    assert queried["rows"][0]["sum"] == float(sum(values))


def test_content_tools_hidden_without_matching_files() -> None:
    visible = select_tools(
        supported_tools=["calculator", "excel_inspect", "python_inspect", "image_ask"],
        modality=None,
        workspace_present=True,
        write_allowed=False,
        allow_workspace_write=False,
        workspace_suffixes=set(),
    )
    assert "excel_inspect" not in visible
    assert "calculator" in visible
