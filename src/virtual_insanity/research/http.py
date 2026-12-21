"""Pinned-destination HTTP retrieval. Redirects are revalidated."""

from __future__ import annotations

import http.client
import socket
import ssl
import time
from collections.abc import Callable
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin

from virtual_insanity.core.errors import ToolError
from virtual_insanity.research.ssrf import MAX_REDIRECTS, Destination, resolve_destination

# Wikimedia throttles (HTTP 429) user agents without contact info; see Sprint 8A RCA.
USER_AGENT = (
    "VirtualInsanity/0.6 (https://github.com/RaulMermans/virtual-insanity) research-gateway"
)
DEFAULT_MAX_BYTES = 2_000_000
REDIRECT_BODY_LIMIT = 4_096
REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
SENSITIVE_HEADERS = frozenset(
    {
        "authorization",
        "proxy-authorization",
        "cookie",
        "set-cookie",
        "x-subscription-token",
        "x-api-key",
        "api-key",
        "x-auth-token",
    }
)


@dataclass
class Retrieved:
    url: str
    final_url: str
    status: int
    content_type: str
    body: bytes
    truncated: bool
    http_requests: int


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


def _origin(dest: Destination) -> tuple[str, str, int]:
    return (dest.scheme, dest.hostname, dest.port)


def has_sensitive_headers(headers: dict[str, str]) -> bool:
    return any(name.lower() in SENSITIVE_HEADERS for name in headers)


def public_headers(headers: dict[str, str]) -> dict[str, str]:
    return {key: value for key, value in headers.items() if key.lower() not in SENSITIVE_HEADERS}


def _read_limited(response: http.client.HTTPResponse, max_bytes: int) -> tuple[bytes, bool]:
    chunks: list[bytes] = []
    total = 0
    truncated = False
    while True:
        if total >= max_bytes:
            extra = response.read(1)
            if extra:
                truncated = True
            break
        piece = response.read(min(65536, max_bytes - total))
        if not piece:
            break
        total += len(piece)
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
    allow_redirects: bool | None = None,
    require_complete: bool = False,
    on_request: Callable[[], None] | None = None,
) -> Retrieved:
    started = time.monotonic()
    extra = dict(headers or {})
    credentialed = has_sensitive_headers(extra)
    mutating = method.upper() != "GET" or body is not None
    follow = not credentialed and not mutating if allow_redirects is None else bool(allow_redirects)
    if credentialed:
        follow = False
    current = url
    first_origin: tuple[str, str, int] | None = None
    hops = 0
    requests = 0
    while hops <= MAX_REDIRECTS:
        remaining = timeout_seconds - (time.monotonic() - started)
        if remaining <= 0:
            raise ToolError("retrieval timed out", code="tool_timeout")
        dest = resolve_destination(current)
        origin = _origin(dest)
        if first_origin is None:
            first_origin = origin
        hop_headers = extra if origin == first_origin else public_headers(extra)
        if credentialed and origin != first_origin:
            raise ToolError(
                "credentialed redirect to an unauthorized origin was rejected",
                code="network_blocked",
            )
        conn = _connection(dest, remaining)
        request_headers = {
            "Host": dest.hostname,
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/json,text/plain,text/csv,application/pdf,*/*;q=0.1",
            "Accept-Language": "en",
            "Connection": "close",
            **hop_headers,
        }
        if body is not None:
            request_headers.setdefault("Content-Type", "application/json")
            request_headers["Content-Length"] = str(len(body))
        try:
            if on_request is not None:
                on_request()
            requests += 1
            conn.request(method, dest.path, body=body, headers=request_headers)
            response = conn.getresponse()
            status = response.status
            location = response.getheader("Location")
            content_type = response.getheader("Content-Type") or "application/octet-stream"
            declared = response.getheader("Content-Length")
            if status in REDIRECT_STATUSES:
                _read_limited(response, REDIRECT_BODY_LIMIT)
                conn.close()
                if not follow:
                    raise ToolError("unexpected redirect rejected", code="network_blocked")
                if not location:
                    raise ToolError("redirect missing location", code="network_blocked")
                hops += 1
                current = urljoin(f"{dest.scheme}://{dest.hostname}{dest.path}", location)
                method = "GET"
                body = None
                extra = public_headers(extra)
                continue
            if status >= 400:
                _read_limited(response, min(2048, max_bytes))
                conn.close()
                raise ToolError(
                    f"retrieval failed with HTTP {status}",
                    code="rate_limited" if status == 429 else "tool_error",
                )
            payload, truncated = _read_limited(response, max_bytes)
            conn.close()
            if declared is not None:
                try:
                    expected = int(declared)
                except ValueError:
                    expected = -1
                if expected >= 0 and (len(payload) < expected or expected > max_bytes):
                    truncated = True
            if require_complete and truncated:
                raise ToolError("download was truncated", code="download_truncated")
            return Retrieved(
                url=url,
                final_url=f"{dest.scheme}://{dest.hostname}{dest.path}",
                status=status,
                content_type=content_type,
                body=payload,
                truncated=truncated,
                http_requests=requests,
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
    url: str,
    *,
    timeout_seconds: float,
    headers: dict[str, str] | None = None,
    allow_redirects: bool | None = None,
    on_request: Callable[[], None] | None = None,
) -> Any:
    import json

    follow = allow_redirects
    if follow is None:
        follow = not has_sensitive_headers(headers or {})
    result = retrieve(
        url,
        timeout_seconds=timeout_seconds,
        headers=headers,
        max_bytes=512_000,
        allow_redirects=follow,
        require_complete=True,
        on_request=on_request,
    )
    try:
        return json.loads(result.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ToolError("search provider returned invalid json", code="tool_error") from exc
