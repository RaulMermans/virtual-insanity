from __future__ import annotations

import json
from typing import Any, ClassVar

import pytest

from virtual_insanity.core.errors import ToolError
from virtual_insanity.research import gateway
from virtual_insanity.research.contamination import hit_is_contaminated, url_is_contaminated


class _FakeConnection:
    requested: ClassVar[list[tuple[str, str, int]]] = []

    def __init__(self, host: str, port: int, timeout: float) -> None:
        self.host, self.port = host, port

    def request(self, method: str, path: str, headers: dict[str, str]) -> None:
        _FakeConnection.requested.append((method, self.host, self.port))

    def getresponse(self) -> Any:
        rows = [
            {"url": "https://example.org/gold", "title": "Gold", "content": "symbol Au"},
            {"url": "https://blog.example/x", "title": "GAIA benchmark answers", "content": ""},
            {"url": "https://huggingface.co/spaces/u/Final_Assignment_Template", "title": "t"},
            {"url": "file:///etc/passwd", "title": "local"},
        ] + [{"url": f"https://example.org/{i}", "title": f"r{i}"} for i in range(10)]
        body = json.dumps({"results": rows}).encode()
        return type("R", (), {"status": 200, "read": lambda self, n: body})()

    def close(self) -> None:
        pass


def test_searxng_results_are_bounded_and_screened(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VI_SEARCH_PROVIDER", "searxng")
    monkeypatch.setattr(gateway.http.client, "HTTPConnection", _FakeConnection)
    out = gateway.search_web("gold", max_results=5, timeout_seconds=5)
    urls = [hit.url for hit in out.results]
    assert urls[0] == "https://example.org/gold"
    assert out.filtered == 2  # benchmark text and final-assignment path
    assert not any(url.startswith("file:") for url in urls)
    assert len(urls) == 3  # max_results counts before screening; never more than requested
    assert _FakeConnection.requested[-1] == ("GET", "127.0.0.1", 8888)


@pytest.mark.parametrize(
    "url", ["http://10.0.0.5:8888", "https://127.0.0.1:8888", "http://user@127.0.0.1:8888"]
)
def test_searxng_endpoint_must_be_plain_loopback(monkeypatch: pytest.MonkeyPatch, url: str) -> None:
    monkeypatch.setenv("VI_SEARCH_PROVIDER", "searxng")
    monkeypatch.setenv("VI_SEARXNG_URL", url)
    with pytest.raises(ToolError) as caught:
        gateway.search_web("gold", max_results=3, timeout_seconds=5)
    assert caught.value.code == "search_unconfigured"


def test_text_signals_and_assignment_paths_are_contaminated() -> None:
    assert hit_is_contaminated("https://x.example/p", "Agents Course Unit 4 final assignment", "")
    assert hit_is_contaminated("https://x.example/p", "My GAIA level 1 solutions", "")
    assert not hit_is_contaminated("https://x.example/p", "Gaia (mythology)", "Greek goddess")
    assert url_is_contaminated("https://huggingface.co/spaces/someone/Final_Assignment_Template")


def test_settings_accept_searxng(monkeypatch: pytest.MonkeyPatch) -> None:
    from virtual_insanity.config import load_settings

    monkeypatch.setenv("VI_SEARCH_PROVIDER", "searxng")
    assert load_settings().search_provider == "searxng"
