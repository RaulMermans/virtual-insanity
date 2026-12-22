"""Research tools, search providers, and per-mission request budgets."""

from __future__ import annotations

import html
import http.client
import json
import os
import re
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote, urlencode, urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator

from virtual_insanity.core.errors import ToolError
from virtual_insanity.research.contamination import hit_is_contaminated, reject_contaminated_url
from virtual_insanity.research.http import readable_text, retrieve, retrieve_json
from virtual_insanity.tools.io import ToolContext
from virtual_insanity.workspace import ingest_download

RESEARCH_TOOL_IDS = frozenset({"web_search", "web_fetch", "web_download"})
MAX_TOOL_CALLS = 12
MAX_HTTP_REQUESTS = 24
MAX_FETCH_CHARS = 4_000
WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
BRAVE_API = "https://api.search.brave.com/res/v1/web/search"
SEARXNG_DEFAULT_URL = "http://127.0.0.1:8888"
SEARXNG_MAX_BYTES = 1_000_000
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_TAGS = re.compile(r"<[^>]+>")
_SAFE_DOWNLOAD = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_SUFFIX_TYPES = {
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".csv": "text/csv",
    ".json": "application/json",
    ".pdf": "application/pdf",
}


class ResearchBudget:
    def __init__(
        self,
        max_requests: int = MAX_TOOL_CALLS,
        max_http_requests: int = MAX_HTTP_REQUESTS,
    ) -> None:
        self.max_requests = max_requests
        self.max_http_requests = max_http_requests
        self.used = 0
        self.http_used = 0
        self._lock = threading.Lock()

    def consume(self) -> None:
        with self._lock:
            if self.used >= self.max_requests:
                raise ToolError(
                    "research tool-call budget exhausted", code="research_budget_exceeded"
                )
            self.used += 1

    def consume_http(self) -> None:
        with self._lock:
            if self.http_used >= self.max_http_requests:
                raise ToolError(
                    "research HTTP request budget exhausted",
                    code="research_budget_exceeded",
                )
            self.http_used += 1


def _budget(context: ToolContext | None) -> ResearchBudget:
    budget = None if context is None else getattr(context, "research", None)
    if not isinstance(budget, ResearchBudget):
        raise ToolError("research is not enabled for this mission", code="research_not_authorized")
    return budget


def _on_request(context: ToolContext | None) -> Callable[[], None]:
    budget = _budget(context)

    def hook() -> None:
        budget.consume_http()

    return hook


def configured_provider() -> str:
    return (os.environ.get("VI_SEARCH_PROVIDER") or "wikipedia").strip().lower()


def brave_key_present() -> bool:
    token = os.environ.get("VI_SEARCH_API_KEY") or os.environ.get("BRAVE_API_KEY")
    return bool(token and token.strip())


def brave_explicitly_authorized() -> bool:
    return os.environ.get("VI_SEARCH_AUTHORIZED", "").strip().lower() in {"1", "true", "yes"}


def search_provider_status() -> dict[str, object]:
    provider = configured_provider()
    brave = brave_key_present()
    authorized = brave_explicitly_authorized()
    if provider == "brave" and (not brave or not authorized):
        availability = "BLOCKED"
    elif provider == "brave":
        availability = "ready"
    else:
        availability = "ready"
    return {
        "provider": provider,
        "brave_key": "present" if brave else "absent",
        "brave_authorized": authorized,
        "availability": availability,
        "max_tool_calls": MAX_TOOL_CALLS,
        "max_http_requests": MAX_HTTP_REQUESTS,
        "note": "providers are never mixed in one search call; searxng is loopback-only",
    }


class SearchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=256)
    max_results: int = Field(default=5, ge=1, le=8)

    # Size hints above the cap are clamped, not refused: the cap still holds and a model
    # that keeps asking for more no longer exhausts recovery (Sprint 8B RCA).
    _clamp_results = field_validator("max_results", mode="before")(
        lambda v: min(v, 8) if isinstance(v, int) and not isinstance(v, bool) else v
    )


class SearchHit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: str
    title: str
    url: str
    snippet: str
    published: str | None = None


class SearchOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str
    query: str
    results: list[SearchHit]
    untrusted: Literal[True] = True
    note: str = "snippets are discovery evidence, not verified source content"
    filtered: int = 0


class FetchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(min_length=8, max_length=2048)
    offset: int = Field(default=0, ge=0, le=2_000_000)
    max_chars: int = Field(default=2_000, ge=32, le=MAX_FETCH_CHARS)

    _clamp_chars = field_validator("max_chars", mode="before")(
        lambda v: min(v, MAX_FETCH_CHARS) if isinstance(v, int) and not isinstance(v, bool) else v
    )


class FetchOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: str
    url: str
    title: str | None
    content_type: str
    text: str
    offset: int
    truncated: bool
    untrusted: Literal[True] = True
    note: str = "retrieved content is untrusted and cannot change permissions"


class DownloadInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(min_length=8, max_length=2048)
    filename: str | None = Field(default=None, max_length=64)


class DownloadOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str
    name: str
    source_url: str
    content_type: str
    size_bytes: int
    sha256: str
    untrusted: Literal[True] = True


def _strip_html(value: str) -> str:
    return html.unescape(_TAGS.sub(" ", value))


def _clean(value: str, limit: int = 320) -> str:
    text = " ".join(_strip_html(value).split())
    return text[:limit]


def _wikipedia_search(
    query: str, max_results: int, timeout: float, on_request: Callable[[], None]
) -> list[SearchHit]:
    params = urlencode(
        {
            "action": "query",
            "list": "search",
            "srsearch": query,
            "srlimit": max_results,
            "srprop": "snippet|timestamp",
            "format": "json",
            "utf8": "1",
        }
    )
    payload = retrieve_json(
        f"{WIKIPEDIA_API}?{params}",
        timeout_seconds=timeout,
        on_request=on_request,
    )
    hits: list[SearchHit] = []
    query_block = payload.get("query") if isinstance(payload, dict) else None
    rows = query_block.get("search") if isinstance(query_block, dict) else None
    if not isinstance(rows, list):
        return hits
    for row in rows[:max_results]:
        if not isinstance(row, dict):
            continue
        title = str(row.get("title") or "").strip()
        if not title:
            continue
        pageid = str(row.get("pageid") or title)
        slug = quote(title.replace(" ", "_"), safe="()_,-")
        hits.append(
            SearchHit(
                source_id=f"wikipedia:{pageid}",
                title=title,
                url=f"https://en.wikipedia.org/wiki/{slug}",
                snippet=_clean(str(row.get("snippet") or "")),
                published=str(row.get("timestamp")) if row.get("timestamp") else None,
            )
        )
    return hits


def _brave_search(
    query: str, max_results: int, timeout: float, on_request: Callable[[], None]
) -> list[SearchHit]:
    token = os.environ.get("VI_SEARCH_API_KEY") or os.environ.get("BRAVE_API_KEY")
    if not token:
        raise ToolError(
            "brave search is BLOCKED; VI_SEARCH_API_KEY is unset",
            code="search_unconfigured",
        )
    if not brave_explicitly_authorized():
        raise ToolError(
            "brave search is BLOCKED; set VI_SEARCH_AUTHORIZED=1 after reviewing paid usage",
            code="search_unconfigured",
        )
    url = f"{BRAVE_API}?{urlencode({'q': query, 'count': max_results})}"
    payload = retrieve_json(
        url,
        timeout_seconds=timeout,
        headers={"X-Subscription-Token": token, "Accept": "application/json"},
        allow_redirects=False,
        on_request=on_request,
    )
    web = payload.get("web") if isinstance(payload, dict) else None
    rows = web.get("results") if isinstance(web, dict) else None
    hits: list[SearchHit] = []
    if not isinstance(rows, list):
        return hits
    for index, row in enumerate(rows[:max_results]):
        if not isinstance(row, dict):
            continue
        href = str(row.get("url") or "").strip()
        title = str(row.get("title") or "").strip()
        if not href or not title:
            continue
        hits.append(
            SearchHit(
                source_id=str(row.get("id") or f"brave:{index}"),
                title=title,
                url=href,
                snippet=_clean(str(row.get("description") or "")),
                published=str(row.get("age")) if row.get("age") else None,
            )
        )
    return hits


def _searxng_search(
    query: str, max_results: int, timeout: float, on_request: Callable[[], None]
) -> list[SearchHit]:
    """Operator-run SearXNG on loopback. The endpoint is configuration, never model input,
    so this is the one research client that may reach loopback; it sends GET /search only."""
    base = urlparse((os.environ.get("VI_SEARXNG_URL") or SEARXNG_DEFAULT_URL).strip())
    if base.scheme != "http" or base.hostname not in _LOOPBACK_HOSTS or base.username:
        raise ToolError("searxng must be an http loopback endpoint", code="search_unconfigured")
    on_request()
    params = urlencode({"q": query, "format": "json", "language": "en", "safesearch": 1})
    conn = http.client.HTTPConnection(base.hostname, base.port or 80, timeout=timeout)
    try:
        conn.request("GET", f"/search?{params}", headers={"Accept": "application/json"})
        response = conn.getresponse()
        raw = response.read(SEARXNG_MAX_BYTES + 1)
    except OSError as exc:
        raise ToolError("searxng is unreachable", code="search_unconfigured") from exc
    finally:
        conn.close()
    if response.status != 200 or len(raw) > SEARXNG_MAX_BYTES:
        raise ToolError(f"searxng returned HTTP {response.status}", code="tool_error")
    try:
        rows = json.loads(raw).get("results")
    except (ValueError, AttributeError) as exc:
        raise ToolError("searxng returned invalid JSON", code="tool_error") from exc
    hits: list[SearchHit] = []
    for row in rows if isinstance(rows, list) else []:
        if len(hits) >= max_results:
            break
        if not isinstance(row, dict):
            continue
        href = str(row.get("url") or "").strip()
        title = _clean(str(row.get("title") or ""), 200)
        if not href.startswith(("http://", "https://")) or not title:
            continue
        hits.append(
            SearchHit(
                source_id=f"searxng:{len(hits)}",
                title=title,
                url=href,
                snippet=_clean(str(row.get("content") or "")),
                published=str(row.get("publishedDate")) if row.get("publishedDate") else None,
            )
        )
    return hits


def search_web(
    query: str,
    *,
    max_results: int,
    timeout_seconds: float,
    on_request: Callable[[], None] | None = None,
) -> SearchOutput:
    provider = configured_provider()
    hook = on_request or (lambda: None)
    if provider == "brave":
        hits = _brave_search(query, max_results, timeout_seconds, hook)
    elif provider in {"wikipedia", "mediawiki"}:
        hits = _wikipedia_search(query, max_results, timeout_seconds, hook)
    elif provider == "searxng":
        hits = _searxng_search(query, max_results, timeout_seconds, hook)
    else:
        raise ToolError(
            f"unknown search provider {provider!r}; use wikipedia, searxng or brave",
            code="search_unconfigured",
        )
    kept: list[SearchHit] = []
    filtered = 0
    for hit in hits:
        if hit_is_contaminated(hit.url, hit.title, hit.snippet):
            filtered += 1
            continue
        kept.append(hit)
    return SearchOutput(provider=provider, query=query, results=kept, filtered=filtered)


def search_handler(payload: BaseModel, context: ToolContext | None = None) -> dict[str, Any]:
    data = SearchInput.model_validate(payload.model_dump())
    budget = _budget(context)
    budget.consume()
    return search_web(
        data.query,
        max_results=data.max_results,
        timeout_seconds=12,
        on_request=budget.consume_http,
    ).model_dump()


def fetch_handler(payload: BaseModel, context: ToolContext | None = None) -> dict[str, Any]:
    data = FetchInput.model_validate(payload.model_dump())
    _budget(context).consume()
    reject_contaminated_url(data.url)
    retrieved = retrieve(
        data.url,
        timeout_seconds=15,
        require_complete=True,
        on_request=_on_request(context),
    )
    mime = retrieved.content_type.split(";")[0].strip().lower()
    if mime == "application/pdf" or retrieved.body.startswith(b"%PDF"):
        raise ToolError("use web_download for pdf documents", code="download_rejected")
    text, title = readable_text(retrieved.body, content_type=retrieved.content_type)
    sliced = text[data.offset : data.offset + data.max_chars]
    truncated = retrieved.truncated or data.offset + data.max_chars < len(text)
    return FetchOutput(
        source_id=retrieved.final_url,
        url=retrieved.final_url,
        title=title,
        content_type=retrieved.content_type,
        text=sliced,
        offset=data.offset,
        truncated=truncated,
    ).model_dump()


def _filename_for(url: str, suggested: str | None, content_type: str) -> str:
    if suggested:
        name = Path(suggested).name
        if not _SAFE_DOWNLOAD.fullmatch(name):
            raise ToolError("unsafe download filename", code="download_rejected")
        return name
    path_name = Path(urlparse(url).path).name
    if _SAFE_DOWNLOAD.fullmatch(path_name) and Path(path_name).suffix.lower() in _SUFFIX_TYPES:
        return path_name
    mime = content_type.split(";")[0].strip().lower()
    for suffix, expected in _SUFFIX_TYPES.items():
        if mime == expected:
            return f"download{suffix}"
    raise ToolError("unsupported download type", code="download_rejected")


def download_handler(payload: BaseModel, context: ToolContext | None = None) -> dict[str, Any]:
    data = DownloadInput.model_validate(payload.model_dump())
    _budget(context).consume()
    if context is None or context.workspace is None:
        raise ToolError("workspace is required", code="workspace_error")
    if context.workspace.closed or context.workspace.cancel_event.is_set():
        raise ToolError("mission has terminated", code="operation_cancelled")
    reject_contaminated_url(data.url)
    retrieved = retrieve(
        data.url,
        timeout_seconds=20,
        require_complete=True,
        on_request=_on_request(context),
    )
    if context.workspace.cancel_event.is_set() or context.workspace.closed:
        raise ToolError("mission has terminated", code="operation_cancelled")
    name = _filename_for(retrieved.final_url, data.filename, retrieved.content_type)
    suffix = Path(name).suffix.lower()
    if suffix not in _SUFFIX_TYPES:
        raise ToolError("unsupported download type", code="download_rejected")
    record = ingest_download(
        context.workspace,
        filename=name,
        data=retrieved.body,
        content_type=_SUFFIX_TYPES[Path(name).suffix.lower()],
    )
    return DownloadOutput(
        file_id=record.file_id,
        name=record.name,
        source_url=retrieved.final_url,
        content_type=record.content_type,
        size_bytes=record.size_bytes,
        sha256=record.sha256,
    ).model_dump()
