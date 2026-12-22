from __future__ import annotations

from typing import Any

import pytest

from virtual_insanity.core.errors import ToolError
from virtual_insanity.research import http as research_http
from virtual_insanity.research.http import has_sensitive_headers, public_headers, retrieve
from virtual_insanity.research.ssrf import Destination


class _FakeResponse:
    def __init__(self, status: int, body: bytes, headers: dict[str, str] | None = None) -> None:
        self.status = status
        self._body = body
        self._offset = 0
        self._headers = headers or {}

    def getheader(self, name: str) -> str | None:
        return self._headers.get(name) or self._headers.get(name.lower())

    def read(self, size: int = -1) -> bytes:
        if size < 0:
            chunk = self._body[self._offset :]
            self._offset = len(self._body)
            return chunk
        chunk = self._body[self._offset : self._offset + size]
        self._offset += len(chunk)
        return chunk


class _FakeConn:
    def __init__(self, responses: list[_FakeResponse]) -> None:
        self._responses = responses
        self.requests: list[dict[str, Any]] = []

    def request(
        self,
        method: str,
        path: str,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.requests.append(
            {"method": method, "path": path, "body": body, "headers": headers or {}}
        )

    def getresponse(self) -> _FakeResponse:
        return self._responses.pop(0)

    def close(self) -> None:
        return None


def _dest(url: str, host: str) -> Destination:
    return Destination(url=url, scheme="https", hostname=host, port=443, ip="8.8.8.8", path="/")


def test_sensitive_headers_stripped() -> None:
    extra = {"Authorization": "Bearer secret", "Accept": "application/json"}
    assert has_sensitive_headers(extra) is True
    assert public_headers(extra) == {"Accept": "application/json"}


def test_credentialed_redirect_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    conn = _FakeConn(
        [
            _FakeResponse(
                302,
                b"ignored-oversize-redirect-body" * 1000,
                {"Location": "https://evil.example/steal", "Content-Type": "text/plain"},
            )
        ]
    )

    def fake_resolve(url: str) -> Destination:
        host = "api.example" if "api.example" in url else "evil.example"
        return _dest(url, host)

    monkeypatch.setattr(research_http, "resolve_destination", fake_resolve)
    monkeypatch.setattr(research_http, "_connection", lambda dest, timeout: conn)
    with pytest.raises(ToolError, match="redirect"):
        retrieve(
            "https://api.example/",
            timeout_seconds=5,
            headers={"X-Subscription-Token": "secret"},
        )
    assert conn.requests[0]["headers"]["X-Subscription-Token"] == "secret"


def test_truncated_download_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    conn = _FakeConn(
        [_FakeResponse(200, b"abcdefghij", {"Content-Type": "text/plain", "Content-Length": "50"})]
    )
    monkeypatch.setattr(research_http, "resolve_destination", lambda url: _dest(url, "example.com"))
    monkeypatch.setattr(research_http, "_connection", lambda dest, timeout: conn)
    with pytest.raises(ToolError, match="truncated"):
        retrieve("https://example.com/file", timeout_seconds=5, max_bytes=4, require_complete=True)


def test_post_does_not_follow_redirect(monkeypatch: pytest.MonkeyPatch) -> None:
    conn = _FakeConn([_FakeResponse(302, b"", {"Location": "https://example.com/elsewhere"})])
    monkeypatch.setattr(research_http, "resolve_destination", lambda url: _dest(url, "example.com"))
    monkeypatch.setattr(research_http, "_connection", lambda dest, timeout: conn)
    with pytest.raises(ToolError, match="redirect"):
        retrieve(
            "https://example.com/submit",
            timeout_seconds=5,
            method="POST",
            body=b'{"answers":[]}',
        )


def test_research_http_budget_distinct_from_tool_calls() -> None:
    from virtual_insanity.research.gateway import ResearchBudget

    budget = ResearchBudget(max_requests=1, max_http_requests=2)
    budget.consume()
    budget.consume_http()
    budget.consume_http()
    with pytest.raises(ToolError, match="HTTP"):
        budget.consume_http()
    with pytest.raises(ToolError, match="tool-call"):
        budget.consume()


def test_rate_limit_is_classified_and_user_agent_has_contact(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Wikimedia throttles agents without contact info; 429 must not hide as tool_error.
    conn = _FakeConn([_FakeResponse(429, b"slow down", {"Content-Type": "text/plain"})])
    monkeypatch.setattr(research_http, "resolve_destination", lambda url: _dest(url, "example.com"))
    monkeypatch.setattr(research_http, "_connection", lambda dest, timeout: conn)
    with pytest.raises(ToolError) as caught:
        retrieve("https://example.com/w/api.php", timeout_seconds=5)
    assert caught.value.code == "rate_limited"
    assert "(https://" in conn.requests[0]["headers"]["User-Agent"]
