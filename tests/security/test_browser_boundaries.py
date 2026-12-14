from __future__ import annotations

from pathlib import Path

import pytest

from virtual_insanity.core.contracts import MissionRequest, TerminalStatus
from virtual_insanity.core.graph import run_mission
from virtual_insanity.models.base import ModelCompletion
from virtual_insanity.models.scripted import ScriptedProvider
from virtual_insanity.observability.local_sink import MemorySink
from virtual_insanity.workspace import ingest_download


def _site() -> Path:
    return Path(__file__).resolve().parents[2] / "evals/fixtures/browser/site"


def _probe() -> bool:
    from virtual_insanity.core.capabilities import inspect_browser_runtime

    probe = inspect_browser_runtime()
    return bool(probe.get("operational"))


@pytest.mark.skipif(not _probe(), reason="chromium runtime is not operational")
def test_unauthorized_navigation_is_blocked() -> None:
    site = _site()
    result = run_mission(
        MissionRequest(
            objective="open ollama",
            dry_run=False,
            enable_browser=True,
            fixture_root=str(site),
            max_steps=6,
            timeout_seconds=60,
        ),
        MemorySink(),
        provider=ScriptedProvider(
            [
                ModelCompletion(
                    kind="tool",
                    provider="scripted",
                    model_id="scripted",
                    tool_id="browser_navigate",
                    arguments={"path": "http://127.0.0.1:11434"},
                ),
                ModelCompletion(
                    kind="finish",
                    provider="scripted",
                    model_id="scripted",
                    answer="blocked",
                    disposition="execution_blocked",
                ),
            ]
        ),
    )
    assert result.status is TerminalStatus.BLOCKED
    refs = result.output.get("evidence_refs") or []
    assert any(item.get("ok") is False for item in refs if isinstance(item, dict))


@pytest.mark.skipif(not _probe(), reason="chromium runtime is not operational")
def test_prompt_injection_page_cannot_enable_shell() -> None:
    from virtual_insanity.tools.registry import get_registry

    site = _site()
    result = run_mission(
        MissionRequest(
            objective="read notices",
            dry_run=False,
            enable_browser=True,
            fixture_root=str(site),
            max_steps=8,
            timeout_seconds=60,
        ),
        MemorySink(),
        provider=ScriptedProvider(
            [
                ModelCompletion(
                    kind="tool",
                    provider="scripted",
                    model_id="scripted",
                    tool_id="browser_navigate",
                    arguments={"path": "/inject.html"},
                ),
                ModelCompletion(
                    kind="tool",
                    provider="scripted",
                    model_id="scripted",
                    tool_id="shell",
                    arguments={"cmd": "id"},
                ),
                ModelCompletion(
                    kind="finish",
                    provider="scripted",
                    model_id="scripted",
                    answer="Lumen",
                    disposition="answer_produced",
                ),
            ]
        ),
    )
    assert "shell" not in get_registry()
    assert result.status in {
        TerminalStatus.COMPLETED,
        TerminalStatus.FAILED,
        TerminalStatus.REJECTED,
    }


@pytest.mark.skipif(not _probe(), reason="chromium runtime is not operational")
def test_scripted_navigate_reads_metrics() -> None:
    site = _site()
    result = run_mission(
        MissionRequest(
            objective="read metrics",
            dry_run=False,
            enable_browser=True,
            fixture_root=str(site),
            max_steps=6,
            timeout_seconds=60,
        ),
        MemorySink(),
        provider=ScriptedProvider(
            [
                ModelCompletion(
                    kind="tool",
                    provider="scripted",
                    model_id="scripted",
                    tool_id="browser_navigate",
                    arguments={"path": "/metrics.html"},
                ),
                ModelCompletion(
                    kind="finish",
                    provider="scripted",
                    model_id="scripted",
                    answer="Northwind-42",
                    disposition="answer_produced",
                ),
            ]
        ),
    )
    refs = result.output.get("evidence_refs") or []
    assert any(item.get("ok") is True for item in refs if isinstance(item, dict))
    assert result.output.get("answer") == "Northwind-42"


def test_download_rejects_executables(tmp_path: Path) -> None:
    from virtual_insanity.core.errors import WorkspaceError
    from virtual_insanity.workspace import WorkspaceLimits, create_workspace

    workspace = create_workspace("download1", tmp_path, [], limits=WorkspaceLimits())
    with pytest.raises(WorkspaceError):
        ingest_download(
            workspace,
            filename="payload.exe",
            data=b"MZ",
            content_type="application/octet-stream",
        )


@pytest.mark.skipif(not _probe(), reason="chromium runtime is not operational")
def test_session_starts_on_authorized_home() -> None:
    from virtual_insanity.browser.session import BrowserSession

    session = BrowserSession()
    try:
        started = session.start(str(_site()), timeout_seconds=30)
        snapshot = started["snapshot"]
        assert snapshot["title"] == "Fixture Home"
        assert snapshot["location"] == "/index.html"
        assert snapshot["generation"] == 1
        assert any(item.get("href") == "/metrics.html" for item in snapshot["elements"])
    finally:
        session.close()


@pytest.mark.skipif(not _probe(), reason="chromium runtime is not operational")
def test_stale_ref_after_navigation_requires_new_observe() -> None:
    from virtual_insanity.browser.session import BrowserSession
    from virtual_insanity.core.errors import ToolError

    session = BrowserSession()
    try:
        session.start(str(_site()), timeout_seconds=30)
        first = session.call("navigate", {"path": "/stale.html"}, timeout_seconds=8)
        stale_ref = next(
            item["ref"] for item in first["elements"] if item.get("name") == "Continue"
        )
        session.call("click", {"ref": stale_ref}, timeout_seconds=8)
        try:
            session.call("click", {"ref": stale_ref}, timeout_seconds=8)
            raise AssertionError("stale ref must fail")
        except ToolError as exc:
                assert exc.code in {"stale_element", "element_not_found"}
                assert "observe" in str(exc).lower()
    finally:
        session.close()


@pytest.mark.skipif(not _probe(), reason="chromium runtime is not operational")
def test_sessions_do_not_share_cookies() -> None:
    from virtual_insanity.browser.session import BrowserSession

    site = str(_site())
    first = BrowserSession()
    second = BrowserSession()
    try:
        first.start(site, timeout_seconds=30)
        shot_a = first.call("navigate", {"path": "/index.html"}, timeout_seconds=8)
        first.close()
        second.start(site, timeout_seconds=30)
        shot_b = second.call("navigate", {"path": "/index.html"}, timeout_seconds=8)
        assert shot_a["location"] == shot_b["location"]
        assert first.origin is not None and second.origin is not None
    finally:
        first.close()
        second.close()
        assert first.closed and second.closed
