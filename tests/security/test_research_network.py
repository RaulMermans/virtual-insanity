from __future__ import annotations

import pytest

from virtual_insanity.core.contracts import ActionRequest, ExecutionMode, MissionRequest
from virtual_insanity.core.errors import AuthorizationError, ToolError
from virtual_insanity.core.graph import run_mission
from virtual_insanity.execution.policy import authorize_action, load_policy
from virtual_insanity.models.base import ModelCompletion
from virtual_insanity.models.scripted import ScriptedProvider
from virtual_insanity.observability.local_sink import MemorySink
from virtual_insanity.research.ssrf import ip_is_public, resolve_destination
from virtual_insanity.tools.registry import RESEARCH_TOOLS, select_tools
from virtual_insanity.workspace import WorkspaceLimits, create_workspace, ingest_download


def test_loopback_and_private_ips_are_not_public() -> None:
    assert ip_is_public("127.0.0.1") is False
    assert ip_is_public("10.0.0.8") is False
    assert ip_is_public("192.168.1.1") is False
    assert ip_is_public("169.254.169.254") is False
    assert ip_is_public("8.8.8.8") is True


def test_localhost_url_rejected() -> None:
    with pytest.raises(ToolError, match=r"not allowed|not public|host"):
        resolve_destination("http://127.0.0.1/secret")
    with pytest.raises(ToolError):
        resolve_destination("http://localhost:11434/api/tags")
    with pytest.raises(ToolError):
        resolve_destination("https://user:pass@example.com/")
    with pytest.raises(ToolError):
        resolve_destination("ftp://example.com/file")


def test_research_tools_hidden_by_default() -> None:
    visible = select_tools(
        supported_tools=["calculator", "web_search", "web_fetch", "web_download"],
        modality=ExecutionMode.PROGRAMMATIC,
        workspace_present=True,
        write_allowed=False,
        allow_workspace_write=False,
        research_enabled=False,
    )
    assert "calculator" in visible
    assert not RESEARCH_TOOLS & set(visible)


def test_unauthorized_research_action_denied() -> None:
    action = ActionRequest(
        action_id="r1",
        modality=ExecutionMode.PROGRAMMATIC,
        tool_id="web_search",
        arguments={"query": "gold"},
    )
    with pytest.raises(AuthorizationError, match="research"):
        authorize_action(action, load_policy(), research_enabled=False)


def test_scripted_research_without_opt_in_is_denied() -> None:
    result = run_mission(
        MissionRequest(objective="search the public web for gold", dry_run=False, max_steps=4),
        MemorySink(),
        provider=ScriptedProvider(
            [
                ModelCompletion(
                    kind="tool",
                    provider="scripted",
                    model_id="scripted",
                    tool_id="web_search",
                    arguments={"query": "gold"},
                ),
                ModelCompletion(
                    kind="finish",
                    provider="scripted",
                    model_id="scripted",
                    answer="blocked",
                    disposition="execution_blocked",
                    unsupported=True,
                ),
            ]
        ),
    )
    assert result.status.value in {"rejected", "blocked", "failed", "completed"}
    refs = result.output.get("evidence_refs") or []
    assert not any(
        isinstance(item, dict) and item.get("tool_id") == "web_search" and item.get("ok") is True
        for item in refs
    )


def test_unsafe_download_rejected(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from virtual_insanity.core.errors import WorkspaceError

    workspace = create_workspace("dltest01", tmp_path, [], limits=WorkspaceLimits())
    with pytest.raises(WorkspaceError):
        ingest_download(
            workspace,
            filename="payload.exe",
            data=b"MZ",
            content_type="application/octet-stream",
        )


def test_out_of_range_fetch_arguments_denied_with_repairable_detail() -> None:
    action = ActionRequest(
        action_id="fetch-undersize",
        tool_id="web_fetch",
        modality=ExecutionMode.PROGRAMMATIC,
        arguments={"url": "https://en.wikipedia.org/wiki/Gold", "max_chars": 7},
    )
    with pytest.raises(AuthorizationError, match="max_chars") as caught:
        authorize_action(action, load_policy(), research_enabled=True)
    assert caught.value.code == "invalid_tool_arguments"


def test_oversized_size_hints_are_clamped_to_the_cap() -> None:
    from virtual_insanity.research.gateway import MAX_FETCH_CHARS, FetchInput, SearchInput

    assert FetchInput(url="https://en.wikipedia.org/wiki/Gold", max_chars=50_000).max_chars == (
        MAX_FETCH_CHARS
    )
    assert SearchInput(query="gold", max_results=50).max_results == 8
    action = ActionRequest(
        action_id="fetch-oversize",
        tool_id="web_fetch",
        modality=ExecutionMode.PROGRAMMATIC,
        arguments={"url": "https://en.wikipedia.org/wiki/Gold", "max_chars": 50_000},
    )
    authorize_action(action, load_policy(), research_enabled=True)
