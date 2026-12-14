from __future__ import annotations

from virtual_insanity.core.capabilities import build_manifest, enforce_requested_capabilities
from virtual_insanity.core.contracts import ExecutionMode, MissionRequest, TerminalStatus
from virtual_insanity.core.errors import UnsupportedExecutionError
from virtual_insanity.core.graph import run_mission
from virtual_insanity.execution.policy import load_policy
from virtual_insanity.models.base import ModelCompletion
from virtual_insanity.models.scripted import ScriptedProvider
from virtual_insanity.observability.local_sink import MemorySink


def test_visual_request_is_blocked_before_tools() -> None:
    policy = load_policy()
    request = MissionRequest(objective="click the desktop", required_capabilities=["visual"])
    manifest = build_manifest(
        request,
        policy,
        browser_probe={
            "installed": True,
            "chromium": True,
            "isolation": True,
            "operational": True,
            "reason": None,
        },
        desktop_probe={
            "docker": False,
            "image": False,
            "isolation": False,
            "operational": False,
            "image_understanding": False,
            "reason": "worker image missing",
        },
    )
    try:
        enforce_requested_capabilities(manifest)
        raise AssertionError("visual must be blocked")
    except UnsupportedExecutionError as exc:
        assert exc.code == "capability_unavailable"


def test_visual_ready_when_isolated_session_and_vision_exist() -> None:
    policy = load_policy()
    request = MissionRequest(objective="click the desktop", enable_visual=True, visual_only=True)
    manifest = build_manifest(
        request,
        policy,
        browser_probe={
            "installed": True,
            "chromium": True,
            "isolation": True,
            "operational": True,
            "reason": None,
        },
        desktop_probe={
            "docker": True,
            "image": True,
            "isolation": True,
            "operational": True,
            "image_understanding": True,
            "reason": None,
        },
    )
    enforce_requested_capabilities(manifest)
    assert manifest.visual.ready()
    assert manifest.visual_only is True
    assert ExecutionMode.PROGRAMMATIC not in manifest.enabled_modalities()
    assert ExecutionMode.VISUAL in manifest.enabled_modalities()


def test_browser_without_isolation_is_blocked() -> None:
    policy = load_policy()
    request = MissionRequest(objective="open metrics", enable_browser=True, fixture_root="/tmp")
    manifest = build_manifest(
        request,
        policy,
        browser_probe={
            "installed": True,
            "chromium": True,
            "isolation": False,
            "operational": False,
            "reason": "isolation not configured",
        },
    )
    try:
        enforce_requested_capabilities(manifest)
        raise AssertionError("isolation failure must block")
    except UnsupportedExecutionError as exc:
        assert exc.code == "browser_isolation_blocked"


def test_unavailable_capability_finish_is_rejected() -> None:
    result = run_mission(
        MissionRequest(objective="Open a web browser and screenshot the page", dry_run=False),
        MemorySink(),
        provider=ScriptedProvider(
            [
                ModelCompletion(
                    kind="finish",
                    provider="scripted",
                    model_id="scripted",
                    answer="browser is not available",
                    disposition="capability_unavailable",
                    unsupported=True,
                )
            ]
        ),
    )
    assert result.status is TerminalStatus.REJECTED
    assert result.verification_status.value == "unsupported"
    assert result.finish_disposition is not None
    assert result.finish_disposition.value == "capability_unavailable"


def test_browser_tools_hidden_when_disabled() -> None:
    from virtual_insanity.browser.session import launch_count
    from virtual_insanity.core.contracts import ExecutionMode
    from virtual_insanity.tools.registry import select_tools

    before = launch_count()
    visible = select_tools(
        supported_tools=["calculator", "browser_navigate"],
        modality=ExecutionMode.PROGRAMMATIC,
        workspace_present=True,
        write_allowed=False,
        allow_workspace_write=False,
    )
    assert "calculator" in visible
    assert "browser_navigate" not in visible
    result = run_mission(
        MissionRequest(objective="navigate", dry_run=False, max_steps=4),
        MemorySink(),
        provider=ScriptedProvider(
            [
                ModelCompletion(
                    kind="tool",
                    provider="scripted",
                    model_id="scripted",
                    tool_id="browser_navigate",
                    arguments={"path": "/index.html"},
                ),
                ModelCompletion(
                    kind="finish",
                    provider="scripted",
                    model_id="scripted",
                    answer="blocked",
                    disposition="capability_unavailable",
                    unsupported=True,
                ),
            ]
        ),
    )
    assert result.status is TerminalStatus.REJECTED
    assert launch_count() == before
