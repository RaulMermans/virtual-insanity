from __future__ import annotations

import os
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def isolated_runtime(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data_dir = tmp_path / "vi-data"
    data_dir.mkdir()
    monkeypatch.setenv("VI_ENV", "test")
    monkeypatch.setenv("VI_DATA_DIR", str(data_dir))
    monkeypatch.setenv("VI_TRACE_ENABLED", "true")
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "false")
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    monkeypatch.delenv("LANGCHAIN_API_KEY", raising=False)
    monkeypatch.delenv("LANGSMITH_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)
    os.environ["VI_DATA_DIR"] = str(data_dir)
    return data_dir
