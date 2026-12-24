"""Browser attachment modes: validation, profile persistence, and CDP ownership rules."""

from __future__ import annotations

import http.client
import json
import shutil
import socket
import subprocess
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from virtual_insanity.browser.attachment import (
    AttachmentMode,
    BrowserAttachment,
    resolve_cdp_endpoint,
    validate_cdp_endpoint,
    validate_user_data_dir,
)
from virtual_insanity.browser.runtime import probe_attachment, probe_browser
from virtual_insanity.browser.session import BrowserSession
from virtual_insanity.core.errors import ToolError, UnsupportedExecutionError
from virtual_insanity.core.live_session import LiveSession, SessionState
from virtual_insanity.execution.policy import load_policy
from virtual_insanity.execution.tool_actuator import ToolActuator
from virtual_insanity.models.scripted import ScriptedProvider

SITE = Path(__file__).resolve().parents[2] / "evals/fixtures/browser/site"
needs_chromium = pytest.mark.skipif(
    not probe_browser()["operational"], reason="chromium runtime is not operational"
)


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _serve(handler: type[BaseHTTPRequestHandler]) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


# --- configuration ---------------------------------------------------------------------


def test_default_attachment_is_isolated() -> None:
    assert BrowserSession().attachment == BrowserAttachment()
    assert BrowserAttachment().mode is AttachmentMode.ISOLATED


@pytest.mark.parametrize(
    "options",
    [
        {"mode": "persistent_profile"},
        {"mode": "cdp_attach"},
        {"user_data_dir": "/tmp/profile"},
        {"cdp_endpoint": "http://127.0.0.1:9222"},
        {"allow_remote_cdp": True},
        {"mode": "cdp_attach", "cdp_endpoint": "http://127.0.0.1:1", "cdp_timeout_seconds": 0},
    ],
)
def test_options_must_match_mode(options: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        BrowserAttachment.model_validate(options)


# --- CDP endpoint rules ----------------------------------------------------------------


@pytest.mark.parametrize(
    "endpoint", ["http://127.0.0.1:9222", "http://localhost:9222", "ws://[::1]:9222/devtools"]
)
def test_loopback_cdp_endpoints_are_accepted(endpoint: str) -> None:
    assert validate_cdp_endpoint(endpoint) == endpoint


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://192.168.1.20:9222",
        "http://0.0.0.0:9222",
        "http://example.com:9222",
        "http://127.0.0.1.example.com:9222",
        "http://localhost.example.com:9222",
        "http://127.0.0.1@example.com:9222",
        "http://user:pw@127.0.0.1:9222",
        "http://127.0.0.1",
        "http://127.0.0.1:notaport",
        "chrome",
        "remote-debugging://chrome",
        "extension://chrome/Default",
        "file:///etc/passwd",
    ],
)
def test_unsafe_cdp_endpoints_are_rejected(endpoint: str) -> None:
    with pytest.raises(UnsupportedExecutionError) as caught:
        validate_cdp_endpoint(endpoint)
    assert caught.value.code == "cdp_endpoint_rejected"


def test_remote_cdp_needs_the_explicit_override() -> None:
    remote = "http://192.168.1.20:9222"
    assert validate_cdp_endpoint(remote, allow_remote=True) == remote
    session = BrowserSession(BrowserAttachment(mode="cdp_attach", cdp_endpoint=remote))
    with pytest.raises(UnsupportedExecutionError, match="allow_remote_cdp"):
        session.start(str(SITE), timeout_seconds=5)
    assert session._process is None


@pytest.mark.parametrize("scheme", ["http", "ws"])
def test_closed_cdp_port_gives_an_actionable_error(scheme: str) -> None:
    port = _free_port()
    session = BrowserSession(
        BrowserAttachment(mode="cdp_attach", cdp_endpoint=f"{scheme}://127.0.0.1:{port}")
    )
    with pytest.raises(UnsupportedExecutionError) as caught:
        session.start(str(SITE), timeout_seconds=5)
    assert caught.value.code == "cdp_unreachable"
    assert f"--remote-debugging-port={port}" in str(caught.value)
    assert session._process is None


def test_silent_cdp_port_respects_the_timeout() -> None:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        attachment = BrowserAttachment(
            mode="cdp_attach",
            cdp_endpoint=f"http://127.0.0.1:{listener.getsockname()[1]}",
            cdp_timeout_seconds=0.3,
        )
        started = time.monotonic()
        with pytest.raises(UnsupportedExecutionError) as caught:
            resolve_cdp_endpoint(attachment)
        assert caught.value.code == "cdp_unreachable"
        assert time.monotonic() - started < 3


@pytest.mark.parametrize(
    ("body", "code"),
    [
        (b"hello", "cdp_unreachable"),
        (b'{"Browser":"x"}', "cdp_unreachable"),
        (
            b'{"webSocketDebuggerUrl":"ws://attacker.example:9222/devtools/browser/x"}',
            "cdp_endpoint_rejected",
        ),
    ],
)
def test_port_that_is_not_a_local_browser_is_refused(body: bytes, code: str) -> None:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = _serve(Handler)
    try:
        attachment = BrowserAttachment(
            mode="cdp_attach", cdp_endpoint=f"http://127.0.0.1:{server.server_address[1]}"
        )
        with pytest.raises(UnsupportedExecutionError) as caught:
            resolve_cdp_endpoint(attachment)
        assert caught.value.code == code
        assert probe_attachment(attachment)["ready"] is False
    finally:
        server.shutdown()


# --- profile directory rules -----------------------------------------------------------


def test_profile_directory_rules(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    chrome = home / ".config/google-chrome"
    (chrome / "Default").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    documents = tmp_path / "documents"
    documents.mkdir()
    (documents / "thesis.txt").write_text("keep", encoding="utf-8")
    link = tmp_path / "link"
    link.symlink_to(documents)
    rejected = [
        Path("relative/profile"),
        Path("/"),
        home,
        tmp_path,
        chrome,
        chrome / "Default",
        documents,
        documents / "thesis.txt",
        link,
        tmp_path / "missing" / "profile",
    ]
    for path in rejected:
        with pytest.raises(UnsupportedExecutionError) as caught:
            validate_user_data_dir(path)
        assert caught.value.code == "browser_profile_rejected", path
    assert (documents / "thesis.txt").read_text(encoding="utf-8") == "keep"
    fresh = tmp_path / "fresh"
    assert validate_user_data_dir(fresh) == fresh
    assert not fresh.exists()


# --- live Chromium ---------------------------------------------------------------------


def _open_page(session: BrowserSession, path: str) -> dict[str, Any]:
    return session.call("navigate", {"path": path}, timeout_seconds=8)


@needs_chromium
def test_persistent_profile_keeps_cookies_and_files(tmp_path: Path) -> None:
    site = tmp_path / "site"
    shutil.copytree(SITE, site)
    (site / "set.html").write_text(
        "<title>set</title><body>set<script>"
        "document.cookie='vi_visit=kept; max-age=3600; path=/'</script></body>",
        encoding="utf-8",
    )
    (site / "show.html").write_text(
        "<title>show</title><body><p id=c></p><script>"
        "document.getElementById('c').textContent='cookie:'+document.cookie</script></body>",
        encoding="utf-8",
    )
    profile = tmp_path / "profile"

    def visit(attachment: BrowserAttachment, *paths: str) -> str:
        session = BrowserSession(attachment)
        try:
            session.start(str(site), timeout_seconds=30)
            text = ""
            for path in paths:
                text = str(_open_page(session, path)["text"])
            return text
        finally:
            session.close()

    keep = BrowserAttachment(mode="persistent_profile", user_data_dir=profile)
    visit(keep, "/set.html")
    assert (profile / "Default").is_dir()
    assert "vi_visit=kept" in visit(keep, "/show.html")
    assert profile.is_dir()
    # The isolated default never sees or keeps it.
    assert "vi_visit" not in visit(BrowserAttachment(), "/show.html")
    assert "vi_visit" not in visit(BrowserAttachment(), "/set.html", "/index.html")


@needs_chromium
@pytest.mark.parametrize("mode", ["isolated", "persistent_profile"])
def test_launched_modes_keep_the_fixture_boundary(tmp_path: Path, mode: str) -> None:
    profile = tmp_path / "profile" if mode == "persistent_profile" else None
    session = BrowserSession(BrowserAttachment(mode=mode, user_data_dir=profile))
    try:
        started = session.start(str(SITE), timeout_seconds=30)
        assert started["snapshot"]["title"] == "Fixture Home"
        with pytest.raises(ToolError) as caught:
            _open_page(session, "http://127.0.0.1:11434")
        assert caught.value.code == "navigation_blocked"
    finally:
        session.close()
    assert session.closed and session._process is None


class _ExternalBrowser:
    """A Chromium this project did not launch through Playwright."""

    def __init__(self, executable: str, profile: Path) -> None:
        self.process = subprocess.Popen(
            [
                executable,
                "--headless=new",
                "--no-sandbox",
                "--no-first-run",
                "--remote-debugging-port=0",
                f"--user-data-dir={profile}",
                "about:blank",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        marker = profile / "DevToolsActivePort"
        deadline = time.monotonic() + 20
        while not (marker.is_file() and marker.read_text().strip()):
            if self.process.poll() is not None or time.monotonic() > deadline:
                self.stop()
                pytest.skip("external chromium could not be started with a debugging port")
            time.sleep(0.05)
        self.port = int(marker.read_text().splitlines()[0])

    def api(self, method: str, path: str) -> Any:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            connection.request(method, path)
            return json.loads(connection.getresponse().read())
        finally:
            connection.close()

    def tabs(self) -> dict[str, str]:
        return {
            item["id"]: item["url"]
            for item in self.api("GET", "/json/list")
            if item["type"] == "page"
        }

    def stop(self) -> None:
        self.process.terminate()
        try:
            self.process.wait(10)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(5)


@pytest.fixture
def external(tmp_path: Path) -> Iterator[_ExternalBrowser]:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        executable = playwright.chromium.executable_path
    if not Path(executable).is_file():
        pytest.skip("chromium binary is not available")
    browser = _ExternalBrowser(executable, tmp_path / "external-profile")
    try:
        yield browser
    finally:
        browser.stop()


@needs_chromium
def test_cdp_attach_uses_one_tab_and_leaves_the_browser_running(
    external: _ExternalBrowser,
) -> None:
    hits: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            hits.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"<title>operator</title>")

        def log_message(self, format: str, *args: object) -> None:
            return

    server = _serve(Handler)
    before = external.tabs()
    endpoint = f"http://127.0.0.1:{external.port}"
    attachment = BrowserAttachment(mode="cdp_attach", cdp_endpoint=endpoint)
    assert probe_attachment(attachment)["ready"] is True
    session = BrowserSession(attachment)
    try:
        started = session.start(str(SITE), timeout_seconds=30)
        assert started["snapshot"]["title"] == "Fixture Home"
        page = _open_page(session, "/reports/index.html")
        assert page["location"] == "/reports/index.html"
        download = next(
            (item["ref"] for item in page["elements"] if item["permit"] == "download"), None
        )
        assert download is not None
        with pytest.raises(ToolError, match="cdp_attach"):
            session.call("download", {"ref": download}, timeout_seconds=8)

        # A tab the operator opens meanwhile is neither closed nor filtered.
        url = f"http://127.0.0.1:{server.server_address[1]}/operator"
        operator_tab = external.api("PUT", f"/json/new?{url}")["id"]
        deadline = time.monotonic() + 5
        while "/operator" not in hits and time.monotonic() < deadline:
            time.sleep(0.05)
        assert "/operator" in hits
        assert _open_page(session, "/metrics.html")["location"] == "/metrics.html"
        assert external.tabs()[operator_tab] == url
        assert len(external.tabs()) == len(before) + 2
    finally:
        session.close()
        server.shutdown()
    assert external.process.poll() is None
    assert external.api("GET", "/json/version")["webSocketDebuggerUrl"]
    remaining = external.tabs()
    assert set(remaining) == {*before, operator_tab}


@needs_chromium
def test_a_live_session_works_in_an_attached_browser(
    external: _ExternalBrowser, tmp_path: Path
) -> None:
    before = external.tabs()
    attachment = BrowserAttachment(
        mode="cdp_attach", cdp_endpoint=f"http://127.0.0.1:{external.port}"
    )
    browser = BrowserSession(attachment)
    policy = load_policy()
    session = LiveSession(
        provider=ScriptedProvider([]),
        actuator=ToolActuator(policy=policy, browser=browser),
        policy=policy,
        prepare=lambda: browser.start(str(SITE), timeout_seconds=30),
    )
    result = session.run("open http://vi.fixtures.test/metrics.html")
    assert result.state is SessionState.COMPLETED
    assert browser.closed and external.process.poll() is None
    assert external.tabs() == before
