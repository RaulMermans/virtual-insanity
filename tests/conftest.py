from __future__ import annotations

import os
from pathlib import Path

import pytest


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--run-live-ollama",
        action="store_true",
        default=False,
        help="run live Ollama qualification tests",
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if config.getoption("--run-live-ollama") or os.environ.get("VI_LIVE_OLLAMA") == "1":
        return
    skip = pytest.mark.skip(reason="live ollama disabled; pass --run-live-ollama")
    for item in items:
        if "live_ollama" in item.keywords:
            item.add_marker(skip)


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
