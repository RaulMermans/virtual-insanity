from __future__ import annotations

import pytest

from virtual_insanity.core.fast_path import FastCommand, FastCommandName, parse_fast_command

FIXTURE = "http://vi.fixtures.test:43210"


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("scroll down", FastCommandName.SCROLL_DOWN),
        ("  Scroll   UP. ", FastCommandName.SCROLL_UP),
        ("please scroll down!", FastCommandName.SCROLL_DOWN),
        ("next tab", FastCommandName.NEXT_TAB),
        ("Switch to the previous tab", FastCommandName.PREVIOUS_TAB),
        ("close this tab", FastCommandName.CLOSE_TAB),
        ("pause", FastCommandName.PAUSE),
        ("Cancel, please", FastCommandName.CANCEL),
        ("stop", FastCommandName.CANCEL),
    ],
)
def test_unambiguous_commands(text: str, name: FastCommandName) -> None:
    assert parse_fast_command(text) == FastCommand(name)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   ",
        "scroll",
        "scroll down a bit",
        "scroll down and click Send",
        "don't scroll down",
        "close all tabs",
        "close tab 3",
        "cancel my subscription",
        "stop the video",
        "pause the music",
        "should I cancel?",
        "open example.com",
        "open the settings page",
        "open https://example.com and log in",
        "scroll down\nsend the email",
        "x" * 5_000,
    ],
)
def test_ambiguous_input_falls_through(text: str) -> None:
    assert parse_fast_command(text) is None


@pytest.mark.parametrize(
    "url", ["https://example.com/", "https://docs.example.co.uk:443/a?b=c", f"{FIXTURE}/x.html"]
)
def test_validated_urls(url: str) -> None:
    command = parse_fast_command(f"open {url}", allowed_origins={FIXTURE})
    assert command == FastCommand(FastCommandName.OPEN_URL, url)


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com/",
        "javascript:alert(1)",
        "file:///etc/passwd",
        "data:text/html,hi",
        "chrome://settings",
        "https://user:pw@example.com/",
        "https://example.com@evil.test/",
        "https://localhost/",
        "https://127.0.0.1/",
        "http://127.0.0.1:11434/",
        "https://[::1]/",
        "https://192.168.1.1/",
        "https://169.254.169.254/latest/",
        "https://2130706433/",
        "https://0x7f.0.0.1/",
        "https://127.1/",
        "https://iris.internal/",
        "https://printer.local/",
        "https://intranet/",
        "https://example.com:8443/",
        "https://exa\\mple.com/",
        "https://example.com:bad/",
        "https://exam\u200bple.com/",
        "https://\u0440\u0430ypal.com/",
        f"{FIXTURE}/x.html",
        "http://vi.fixtures.test:43211/x.html",
        f"{FIXTURE}@evil.test/",
    ],
)
def test_unsafe_urls_fall_through(url: str) -> None:
    allowed = {FIXTURE} if url != f"{FIXTURE}/x.html" else set()
    assert parse_fast_command(f"open {url}", allowed_origins=allowed) is None
