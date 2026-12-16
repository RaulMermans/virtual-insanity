"""Routing rejects authority and switch attempts before tool execution."""

from pathlib import Path

import pytest

from virtual_insanity.browser.session import launch_count
from virtual_insanity.core import agent
from virtual_insanity.core.capabilities import (
    CapabilityManifest,
    CapabilityState,
    enforce_requested_capabilities,
)
from virtual_insanity.core.contracts import (
    AnswerAcceptance,
    ExecutionMode,
    MissionRequest,
    TerminalStatus,
)
from virtual_insanity.core.errors import ToolError, UnsupportedExecutionError
from virtual_insanity.core.graph import run_mission
from virtual_insanity.core.routing import RouteReason, decide_route
from virtual_insanity.execution.policy import load_policy
from virtual_insanity.models.base import ModelCompletion
from virtual_insanity.models.scripted import ScriptedProvider
from virtual_insanity.observability.events import EventType
from virtual_insanity.observability.local_sink import MemorySink
from virtual_insanity.tools.registry import get_registry


def _manifest(*, browser: bool = True, visual: bool = True) -> CapabilityManifest:
    ready = CapabilityState(available=True, enabled=True, authorized=True)
    disabled = CapabilityState(available=True, enabled=False, authorized=True)
    return CapabilityManifest(
        programmatic=ready,
        browser=ready if browser else disabled,
        visual=ready if visual else disabled,
        research=disabled,
        isolation_configured=True,
    )


def test_route_records_trusted_tool_modality_and_evidence() -> None:
    decision = decide_route(
        get_registry()["browser_extract"],
        manifest=_manifest(),
        required_capabilities=("browser",),
        previous_modality=ExecutionMode.PROGRAMMATIC,
        transitions=(),
        remaining_tool_calls=4,
        evidence_dependencies=("act-0001",),
    )
    assert decision.selected_modality is ExecutionMode.BROWSER
    assert decision.reason_code is RouteReason.REQUIRED_CAPABILITY
    assert decision.required_tools == ("browser_extract",)
    assert decision.evidence_dependencies == ("act-0001",)


def test_disabled_modality_cannot_be_selected() -> None:
    with pytest.raises(UnsupportedExecutionError, match="unavailable"):
        decide_route(
            get_registry()["browser_extract"],
            manifest=_manifest(browser=False),
            required_capabilities=(),
            previous_modality=None,
            transitions=(),
            remaining_tool_calls=3,
        )


def test_mission_modality_allowlist_blocks_unrequested_tools() -> None:
    from virtual_insanity.core.capabilities import build_manifest

    request = MissionRequest(
        objective="Read an isolated fixture",
        enable_browser=True,
        allowed_modalities=[ExecutionMode.BROWSER],
        required_capabilities=["browser"],
    )
    manifest = build_manifest(
        request,
        load_policy(),
        browser_probe={
            "installed": True,
            "chromium": True,
            "isolation": True,
            "operational": True,
        },
        desktop_probe={"docker": False, "image": False, "isolation": False},
    )
    assert manifest.enabled_modalities() == {ExecutionMode.BROWSER}
    with pytest.raises(ValueError, match="excluded"):
        MissionRequest(
            objective="Impossible",
            allowed_modalities=[ExecutionMode.PROGRAMMATIC],
            required_capabilities=["browser"],
        )


def test_unavailable_optional_visual_does_not_block_programmatic_route() -> None:
    ready = CapabilityState(available=True, enabled=True, authorized=True)
    unavailable = CapabilityState(available=False, enabled=True, authorized=True)
    manifest = CapabilityManifest(
        programmatic=ready,
        browser=unavailable,
        visual=unavailable,
        research=unavailable,
    )
    enforce_requested_capabilities(manifest, required_capabilities=set())
    decision = decide_route(
        get_registry()["calculator"],
        manifest=manifest,
        required_capabilities=(),
        previous_modality=None,
        transitions=(),
        remaining_tool_calls=2,
    )
    assert decision.selected_modality is ExecutionMode.PROGRAMMATIC


def test_optional_modality_probes_do_not_launch_workers(monkeypatch: pytest.MonkeyPatch) -> None:
    from virtual_insanity.core import capabilities

    calls: list[tuple[str, bool]] = []

    def browser_probe(*, launch_probe: bool = True) -> dict[str, bool]:
        calls.append(("browser", launch_probe))
        return {"installed": True, "chromium": True, "isolation": True, "operational": True}

    def desktop_probe(*, skip_live_probe: bool = False) -> dict[str, bool]:
        calls.append(("desktop", skip_live_probe))
        return {
            "docker": True,
            "image": True,
            "isolation": True,
            "image_understanding": True,
        }

    monkeypatch.setattr(capabilities, "inspect_browser_runtime", browser_probe)
    monkeypatch.setattr(capabilities, "inspect_desktop_runtime", desktop_probe)
    request = MissionRequest(
        objective="Calculate 2 + 2",
        enable_browser=True,
        enable_visual=True,
        adaptive_routing=True,
    )
    manifest = capabilities.build_manifest(request, load_policy())
    assert manifest.enabled_modalities() == set(ExecutionMode)
    assert calls == [("browser", False), ("desktop", True)]


def test_policy_denial_precedes_runtime_probe(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def forbidden_probe(request: MissionRequest, policy: object) -> CapabilityManifest:
        raise AssertionError("runtime probe must not run")

    monkeypatch.setattr(agent, "build_manifest", forbidden_probe)
    policy = load_policy().model_copy(update={"allow_browser": False})
    result = agent.run_agent_mission(
        MissionRequest(
            objective="Open the required fixture",
            dry_run=False,
            enable_browser=True,
            fixture_root="/tmp/unused-fixture",
        ),
        MemorySink(),
        provider=ScriptedProvider(),
        policy=policy,
        data_dir=tmp_path,
    )
    assert result.status is TerminalStatus.BLOCKED
    assert result.error is not None and result.error.code == "browser_not_authorized"


def test_switch_budget_and_oscillation() -> None:
    spec = get_registry()["browser_extract"]
    for history in (
        (ExecutionMode.BROWSER, ExecutionMode.PROGRAMMATIC),
        (ExecutionMode.VISUAL, ExecutionMode.BROWSER, ExecutionMode.PROGRAMMATIC),
    ):
        with pytest.raises(UnsupportedExecutionError):
            decide_route(
                spec,
                manifest=_manifest(),
                required_capabilities=(),
                previous_modality=ExecutionMode.PROGRAMMATIC,
                transitions=history,
                remaining_tool_calls=4,
            )


def test_lazy_sessions_leave_unused_browser_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VI_LAZY_SESSIONS", "1")
    monkeypatch.setattr(agent, "build_manifest", lambda request, policy: _manifest())
    before = launch_count()
    sink = MemorySink()
    result = run_mission(
        MissionRequest(
            objective="Calculate 2 + 2",
            dry_run=False,
            enable_browser=True,
            adaptive_routing=True,
            fixture_root="/tmp/unused-fixture",
            acceptance=AnswerAcceptance(exact="4"),
        ),
        sink,
        provider=ScriptedProvider(
            [
                ModelCompletion(
                    kind="tool",
                    provider="scripted",
                    model_id="scripted",
                    tool_id="calculator",
                    arguments={"expression": "2 + 2"},
                ),
                ModelCompletion(
                    kind="finish",
                    provider="scripted",
                    model_id="scripted",
                    answer="4",
                    disposition="answer_produced",
                ),
            ]
        ),
    )
    assert result.status is TerminalStatus.SUCCEEDED, (result.error, result.output)
    assert launch_count() == before
    assert not any(event.event_type is EventType.BROWSER_STARTED for event in sink.events)


def test_failed_browser_start_closes_session(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from virtual_insanity.browser import session as browser_module

    closed: list[bool] = []

    class FailedBrowser:
        def start(self, fixture_root: str, *, timeout_seconds: float) -> None:
            raise ToolError("startup failed", code="browser_error")

        def close(self) -> None:
            closed.append(True)

    monkeypatch.setattr(browser_module, "BrowserSession", FailedBrowser)
    monkeypatch.setattr(agent, "build_manifest", lambda request, policy: _manifest())
    with pytest.raises(ToolError, match="startup failed"):
        agent.run_agent_mission(
            MissionRequest(
                objective="Open a fixture page",
                dry_run=False,
                enable_browser=True,
                fixture_root="/tmp/unused-fixture",
            ),
            MemorySink(),
            provider=ScriptedProvider(),
            policy=load_policy(),
            data_dir=tmp_path,
        )
    assert closed == [True]
