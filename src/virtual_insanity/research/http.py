"""Pinned-destination HTTP retrieval. Redirects are revalidated."""

from __future__ import annotations

import http.client
import socket
import ssl
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin

from virtual_insanity.core.errors import ToolError
from virtual_insanity.research.ssrf import MAX_REDIRECTS, Destination, resolve_destination

USER_AGENT = "VirtualInsanity/0.4 research-gateway"
DEFAULT_MAX_BYTES = 2_000_000
REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})


@dataclass
class Retrieved:
    url: str
    final_url: str
    status: int
    content_type: str
    body: bytes
    truncated: bool


class _HTMLText(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.chunks: list[str] = []
        self.title_chunks: list[str] = []
        self._skip = 0
        self._title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "noscript"}:
            self._skip += 1
        elif tag == "title":
            self._title = True
        elif tag in {"p", "div", "br", "li", "h1", "h2", "h3", "tr"}:
            self.chunks.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript"} and self._skip:
            self._skip -= 1
        elif tag == "title":
            self._title = False

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        text = " ".join(data.split())
        if not text:
            return
        if self._title:
            self.title_chunks.append(text)
        else:
            self.chunks.append(text)


def readable_text(html: bytes, *, content_type: str) -> tuple[str, str | None]:
    mime = content_type.split(";")[0].strip().lower()
    if mime in {"application/json", "text/plain", "text/csv", "text/markdown"}:
        return html.decode("utf-8", errors="replace"), None
    parser = _HTMLText()
    parser.feed(html.decode("utf-8", errors="replace"))
    parser.close()
    title = " ".join(parser.title_chunks).strip() or None
    body = " ".join(parser.chunks)
    body = "\n".join(line.strip() for line in body.splitlines() if line.strip())
    return body, title


class _PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, dest: Destination, timeout: float) -> None:
        self._ssl_context = ssl.create_default_context()
        super().__init__(dest.hostname, dest.port, timeout=timeout, context=self._ssl_context)
        self._dest = dest

    def connect(self) -> None:
        sock = socket.create_connection((self._dest.ip, self._dest.port), self.timeout)
        self.sock = self._ssl_context.wrap_socket(sock, server_hostname=self._dest.hostname)


class _PinnedHTTP(http.client.HTTPConnection):
    def __init__(self, dest: Destination, timeout: float) -> None:
        super().__init__(dest.hostname, dest.port, timeout=timeout)
        self._dest = dest

    def connect(self) -> None:
        self.sock = socket.create_connection((self._dest.ip, self._dest.port), self.timeout)


def _connection(dest: Destination, timeout: float) -> http.client.HTTPConnection:
    if dest.scheme == "https":
        return _PinnedHTTPS(dest, timeout)
    return _PinnedHTTP(dest, timeout)


def _read_limited(response: http.client.HTTPResponse, max_bytes: int) -> tuple[bytes, bool]:
    chunks: list[bytes] = []
    total = 0
    truncated = False
    while True:
        piece = response.read(min(65536, max_bytes - total + 1))
        if not piece:
            break
        total += len(piece)
        if total > max_bytes:
            chunks.append(piece[: max(0, max_bytes - (total - len(piece)))])
            truncated = True
            break
        chunks.append(piece)
    return b"".join(chunks), truncated


def retrieve(
    url: str,
    *,
    timeout_seconds: float,
    max_bytes: int = DEFAULT_MAX_BYTES,
    headers: dict[str, str] | None = None,
    method: str = "GET",
    body: bytes | None = None,
) -> Retrieved:
    current = url
    extra = headers or {}
    for _ in range(MAX_REDIRECTS + 1):
        dest = resolve_destination(current)
        conn = _connection(dest, timeout_seconds)
        request_headers = {
            "Host": dest.hostname,
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/json,text/plain,text/csv,application/pdf,*/*;q=0.1",
            "Accept-Language": "en",
            "Connection": "close",
            **extra,
        }
        if body is not None:
            request_headers.setdefault("Content-Type", "application/json")
            request_headers["Content-Length"] = str(len(body))
        try:
            conn.request(method, dest.path, body=body, headers=request_headers)
            response = conn.getresponse()
            status = response.status
            location = response.getheader("Location")
            content_type = response.getheader("Content-Type") or "application/octet-stream"
            if status in REDIRECT_STATUSES:
                response.read()
                conn.close()
                if not location:
                    raise ToolError("redirect missing location", code="network_blocked")
                current = urljoin(f"{dest.scheme}://{dest.hostname}{dest.path}", location)
                continue
            if status >= 400:
                body, _ = _read_limited(response, min(2048, max_bytes))
                conn.close()
                raise ToolError(f"retrieval failed with HTTP {status}", code="tool_error")
            body, truncated = _read_limited(response, max_bytes)
            conn.close()
            return Retrieved(
                url=url,
                final_url=f"{dest.scheme}://{dest.hostname}{dest.path}",
                status=status,
                content_type=content_type,
                body=body,
                truncated=truncated,
            )
        except ToolError:
            conn.close()
            raise
        except TimeoutError as exc:
            conn.close()
            raise ToolError("retrieval timed out", code="tool_timeout") from exc
        except OSError as exc:
            conn.close()
            raise ToolError(
                f"retrieval failed: {type(exc).__name__}", code="network_blocked"
            ) from exc
    raise ToolError("too many redirects", code="network_blocked")


def retrieve_json(
    url: str, *, timeout_seconds: float, headers: dict[str, str] | None = None
) -> Any:
    import json

    result = retrieve(url, timeout_seconds=timeout_seconds, headers=headers, max_bytes=512_000)
    try:
        return json.loads(result.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ToolError("search provider returned invalid json", code="tool_error") from exc
