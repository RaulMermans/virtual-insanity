"""Zero-model parser for a few unambiguous operator commands.

Anything else returns None and follows the normal agent flow. A parsed command is only a
proposal: it still passes the policy, exclusions, and approval gate.
"""

from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass
from enum import StrEnum
from urllib.parse import urlsplit

from virtual_insanity.core.errors import ToolError
from virtual_insanity.research.ssrf import parse_url

MAX_COMMAND_CHARS = 2_200


class FastCommandName(StrEnum):
    SCROLL_UP = "scroll_up"
    SCROLL_DOWN = "scroll_down"
    NEXT_TAB = "next_tab"
    PREVIOUS_TAB = "previous_tab"
    CLOSE_TAB = "close_tab"
    OPEN_URL = "open_url"
    PAUSE = "pause"
    CANCEL = "cancel"


@dataclass(frozen=True)
class FastCommand:
    name: FastCommandName
    argument: str | None = None


_PHRASES = {
    "scroll up": FastCommandName.SCROLL_UP,
    "page up": FastCommandName.SCROLL_UP,
    "scroll down": FastCommandName.SCROLL_DOWN,
    "page down": FastCommandName.SCROLL_DOWN,
    "next tab": FastCommandName.NEXT_TAB,
    "switch tab": FastCommandName.NEXT_TAB,
    "switch tabs": FastCommandName.NEXT_TAB,
    "switch to the next tab": FastCommandName.NEXT_TAB,
    "switch to next tab": FastCommandName.NEXT_TAB,
    "previous tab": FastCommandName.PREVIOUS_TAB,
    "switch to the previous tab": FastCommandName.PREVIOUS_TAB,
    "switch to previous tab": FastCommandName.PREVIOUS_TAB,
    "close tab": FastCommandName.CLOSE_TAB,
    "close this tab": FastCommandName.CLOSE_TAB,
    "close the tab": FastCommandName.CLOSE_TAB,
    "close the current tab": FastCommandName.CLOSE_TAB,
    "pause": FastCommandName.PAUSE,
    "cancel": FastCommandName.CANCEL,
    "stop": FastCommandName.CANCEL,
    "abort": FastCommandName.CANCEL,
}
_OPEN = re.compile(r"(?:open|go to|navigate to|visit) (\S+)", re.IGNORECASE)
_DOMAIN = re.compile(r"(?:[a-z0-9-]+\.)+(?:[a-z]{2,}|xn--[a-z0-9-]+)")


def url_origin(url: str) -> str | None:
    """Scheme, host, and explicit port, or None when the URL is malformed or has userinfo."""

    if not url.isprintable() or "\\" in url or any(char.isspace() for char in url):
        return None
    try:
        parsed = urlsplit(url)
        host, port = parsed.hostname, parsed.port
    except ValueError:
        return None
    if not host or parsed.scheme not in {"http", "https"} or "@" in parsed.netloc:
        return None
    return f"{parsed.scheme}://{host}" + (f":{port}" if port is not None else "")


def validate_fast_url(url: str, allowed_origins: Collection[str] = ()) -> str | None:
    """Accept a public https URL on a real domain name, or an explicitly allowed origin."""

    origin = url_origin(url)
    if origin is None:
        return None
    if origin in allowed_origins:
        return url
    try:
        scheme, host, _port, _path = parse_url(url)
    except (ToolError, ValueError):
        return None
    # Requiring an alphabetic suffix also rejects numeric and hexadecimal IP spellings.
    if scheme != "https" or not _DOMAIN.fullmatch(host):
        return None
    return url


def parse_fast_command(text: str, *, allowed_origins: Collection[str] = ()) -> FastCommand | None:
    """Return a command only when the entire input is one known imperative."""

    if not text or len(text) > MAX_COMMAND_CHARS:
        return None
    stripped = text.strip()
    phrase = " ".join(stripped.lower().rstrip(".!").split())
    phrase = phrase.removeprefix("please ").removesuffix(" please").rstrip(",")
    name = _PHRASES.get(phrase)
    if name is not None:
        return FastCommand(name)
    match = _OPEN.fullmatch(stripped)
    if match is None:
        return None
    url = validate_fast_url(match[1], allowed_origins)
    return None if url is None else FastCommand(FastCommandName.OPEN_URL, url)
