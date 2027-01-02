"""One live session across the factory provider, tools, fixture browser, and host desktop."""

from __future__ import annotations

import json
import multiprocessing
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from virtual_insanity.browser.attachment import BrowserAttachment
from virtual_insanity.browser.runtime import probe_browser
from virtual_insanity.browser.session import BrowserSession
from virtual_insanity.config import Settings
from virtual_insanity.core.errors import (
    ConfigurationError,
    UnsupportedExecutionError,
    VirtualInsanityError,
)
from virtual_insanity.core.live_session import (
    LiveEventType,
    LiveSession,
    SessionState,
)
from virtual_insanity.desktop.fake_host import FakeHostDriver, demo_desktop
from virtual_insanity.desktop.host_driver import HostActuator
from virtual_insanity.execution.autonomy import ApprovalDecision, AutonomyMode
from virtual_insanity.execution.policy import ExecutionPolicy, load_policy
from virtual_insanity.execution.tool_actuator import CombinedActuator, ToolActuator
from virtual_insanity.models.base import ModelCompletion, ModelRequest
from virtual_insanity.models.factory import provider_from_settings
from virtual_insanity.models.halo import MAX_TOOLS
from virtual_insanity.models.scripted import load_script
from virtual_insanity.observability.local_sink import MemorySink
from virtual_insanity.sdk.telemetry import RunTelemetry, summarize_trace_events
from virtual_insanity.workspace import create_workspace

SITE = Path(__file__).resolve().parents[2] / "evals/fixtures/browser/site"
ASK, GUIDE, DRIVE = AutonomyMode.ASK_RISKY, AutonomyMode.GUIDE, AutonomyMode.DRIVE
needs_chromium = pytest.mark.skipif(
    not probe_browser()["operational"], reason="chromium runtime is not operational"
)


def tool(tool_id: str, **arguments: Any) -> ModelCompletion:
    return ModelCompletion(
        kind="tool", provider="s", model_id="s", tool_id=tool_id, arguments=arguments
    )


DONE = ModelCompletion(
    kind="finish", provider="s", model_id="s", answer="done", disposition="objective_completed"
)
SEND, BOLD = tool("host_click", node_id="send"), tool("host_click", node_id="bold")


class Recorder:
    """The factory's scripted provider, keeping every request. ``name:X`` picks a page ref."""

    def __init__(self, script: list[ModelCompletion], hook: Callable[[int], None] | None) -> None:
        copies = [item.model_copy(deep=True) for item in script]
        self._inner = provider_from_settings(Settings(), provider_name="scripted", script=copies)
        self._hook = hook
        self.requests: list[ModelRequest] = []

    def describe(self) -> Any:
        return self._inner.describe()

    def complete(self, request: ModelRequest) -> ModelCompletion:
        self.requests.append(request)
        if self._hook is not None:
            self._hook(len(self.requests))
        completion = self._inner.complete(request)
        wanted = str(completion.arguments.get("ref") or "")
        if wanted.startswith("name:"):
            elements = (request.current_page or {})["elements"]
            completion.arguments["ref"] = next(
                item["ref"] for item in elements if item["name"] == wanted[5:]
            )
        return completion


class Rig:
    def __init__(
        self,
        tmp_path: Path,
        script: list[ModelCompletion],
        mode: AutonomyMode = ASK,
        *,
        attachment: BrowserAttachment | None = None,
        policy: ExecutionPolicy | None = None,
        hook: Callable[[int], None] | None = None,
        **options: Any,
    ) -> None:
        policy = policy or load_policy()
        policy = policy.model_copy(update={"allow_host_desktop": True})
        self.host: FakeHostDriver = demo_desktop()
        self.browser = None if attachment is None else BrowserSession(attachment)
        self.provider = Recorder(script, hook)
        self.sink = MemorySink()
        browser = self.browser
        if browser is not None:
            options["prepare"] = lambda: browser.start(str(SITE), timeout_seconds=30)
        self.session = LiveSession(
            provider=self.provider,
            actuator=CombinedActuator(
                ToolActuator(
                    policy=policy,
                    workspace=create_workspace("wiring01", tmp_path / "data", []),
                    browser=browser,
                ),
                HostActuator(self.host, policy),
            ),
            policy=policy,
            mode=mode,
            trace_sink=self.sink,
            **options,
        )

    def of(self, kind: LiveEventType) -> list[Any]:
        return [event for event in self.session.events if event.type is kind]

    def clicked(self) -> list[str | None]:
        return [action.node_id for action in self.host.actions]

    def telemetry(self) -> RunTelemetry:
        return summarize_trace_events(self.session.session_id, self.sink.events)

    def assert_released(self) -> None:
        assert self.host.closed
        assert self.browser is None or self.browser.closed
        assert not [p for p in multiprocessing.active_children() if p.name == "vi-browser"]


# --- browser and desktop in one session ------------------------------------------------


@needs_chromium
@pytest.mark.parametrize("mode", ["isolated", "persistent_profile"])
def test_one_session_reads_the_browser_and_writes_the_desktop(tmp_path: Path, mode: str) -> None:
    profile = tmp_path / "profile" if mode == "persistent_profile" else None
    script = [
        tool("browser_navigate", path="/metrics.html"),
        tool("host_observe"),
        tool("host_type", node_id="body", text="Northwind-42"),
        tool("browser_observe"),
        DONE,
    ]
    rig = Rig(tmp_path, script, attachment=BrowserAttachment(mode=mode, user_data_dir=profile))
    assert rig.session.run("copy the site code into the note").state is SessionState.COMPLETED
    pages = [request.current_page or {} for request in rig.provider.requests]
    # The model always sees the surface it used last.
    assert pages[0]["location"] == "/index.html"
    assert "Northwind-42" in pages[1]["text"]
    assert pages[2]["active_app"] == "Notes"
    assert next(n for n in pages[3]["nodes"] if n["node_id"] == "body")["value"] == "Northwind-42"
    assert pages[4]["location"] == "/metrics.html"
    rig.assert_released()
    report = rig.telemetry()
    assert report.executed_modalities == ["browser", "host_desktop"]
    assert report.terminal_status == "completed"
    assert (report.resource_usage.model_calls, report.resource_usage.tool_calls) == (5, 4)
    assert [call.decision for call in report.tool_calls] == ["execute"] * 4


@needs_chromium
def test_guide_annotates_both_surfaces_and_changes_neither(tmp_path: Path) -> None:
    script = [tool("browser_click", ref="name:Metrics"), BOLD, tool("browser_observe"), DONE]
    rig = Rig(tmp_path, script, GUIDE, attachment=BrowserAttachment())
    assert rig.session.run("show me").state is SessionState.COMPLETED
    hints = [event.overlay for event in rig.of(LiveEventType.OVERLAY_HINT)]
    assert [hint["kind"] for hint in hints] == ["callout", "circle"]
    assert rig.host.actions == []
    page = rig.provider.requests[-1].current_page
    assert page is not None and page["location"] == "/index.html"
    rig.assert_released()


@needs_chromium
def test_fast_open_names_the_site_by_its_fixed_host(tmp_path: Path) -> None:
    rig = Rig(tmp_path, [], attachment=BrowserAttachment())
    result = rig.session.run("open http://vi.fixtures.test/metrics.html")
    assert result.state is SessionState.COMPLETED and rig.provider.requests == []
    assert [event.tool_id for event in rig.of(LiveEventType.STEP_COMPLETED)] == ["browser_navigate"]


@needs_chromium
def test_start_page_survives_other_tools_and_is_withheld_when_excluded(tmp_path: Path) -> None:
    script = [tool("calculator", expression="1+1"), DONE]
    rig = Rig(tmp_path / "a", script, attachment=BrowserAttachment())
    rig.session.run("add")
    page = rig.provider.requests[1].current_page
    assert page is not None and page["location"] == "/index.html"

    policy = load_policy().model_copy(update={"excluded_domains": ["fixtures.test"]})
    rig = Rig(tmp_path / "b", [DONE], attachment=BrowserAttachment(), policy=policy)
    rig.session.run("read")
    assert (rig.provider.requests[0].current_page or {}).get("withheld") is True
    assert "Fixture Home" not in rig.provider.requests[0].model_dump_json()


@needs_chromium
def test_closing_while_the_browser_launches_leaves_no_process() -> None:
    browser = BrowserSession()
    errors: list[Exception] = []

    def launch() -> None:
        try:
            browser.start(str(SITE), timeout_seconds=30)
        except UnsupportedExecutionError as exc:
            errors.append(exc)

    thread = threading.Thread(target=launch)
    browser.closed = True  # As if close() ran just before the process was created.
    thread.start()
    thread.join(30)
    assert errors and not multiprocessing.active_children()


# --- approval --------------------------------------------------------------------------


def test_declined_action_never_runs_and_the_model_adapts(tmp_path: Path) -> None:
    rig = Rig(tmp_path, [SEND, BOLD, DONE])
    held = rig.session.run("send the note")
    assert held.approval_id and rig.host.actions == []
    result = rig.session.resolve_approval(held.approval_id, ApprovalDecision.DECLINE)
    assert result.state is SessionState.COMPLETED
    assert rig.provider.requests[1].last_error_class == "approval_declined"
    assert rig.clicked() == ["bold"]
    report = rig.telemetry()
    assert report.authorization_denials == 1
    assert "approval_declined" not in [call.error_class for call in report.tool_calls]
    rig.assert_released()


def test_accepted_action_runs_once_without_repeating_earlier_steps(tmp_path: Path) -> None:
    calc = tool("calculator", expression="2+2")
    rig = Rig(tmp_path, [calc, BOLD, SEND, DONE])
    held = rig.session.run("work, then send")
    assert held.approval_id and rig.clicked() == ["bold"]
    rig.session.resolve_approval(held.approval_id, ApprovalDecision.ACCEPT)
    assert rig.clicked() == ["bold", "send"]
    ran = [event.tool_id for event in rig.of(LiveEventType.STEP_COMPLETED)]
    assert ran == ["calculator", "host_click", "host_click"]
    assert rig.telemetry().tool_calls[-1].decision == "accepted"


def test_an_answer_can_be_recorded_before_continuing(tmp_path: Path) -> None:
    rig = Rig(tmp_path, [SEND, DONE])
    held = rig.session.run("send")
    assert held.approval_id
    with pytest.raises(VirtualInsanityError):
        rig.session.proceed()
    rig.session.answer_approval(held.approval_id, ApprovalDecision.ACCEPT)
    assert rig.host.actions == []
    with pytest.raises(VirtualInsanityError):  # The same id cannot be answered twice.
        rig.session.answer_approval(held.approval_id, ApprovalDecision.DECLINE)
    assert rig.session.proceed().state is SessionState.COMPLETED
    assert rig.clicked() == ["send"]


# --- operator input --------------------------------------------------------------------


def test_steering_changes_the_next_turn(tmp_path: Path) -> None:
    class Follows(Recorder):
        def complete(self, request: ModelRequest) -> ModelCompletion:
            completion = super().complete(request)
            if completion.tool_id and "Operator update: use Bold" in request.objective:
                completion.arguments = {"node_id": "bold"}
            return completion

    body = tool("host_click", node_id="body")
    rig = Rig(tmp_path, [body, body, DONE])
    rig.provider = Follows(
        [body, body, DONE], lambda count: rig.session.steer("use Bold") if count == 1 else None
    )
    rig.session._provider = rig.provider
    rig.session.run("click the body")
    assert rig.clicked() == ["body", "bold"]


def test_input_after_the_end_is_refused(tmp_path: Path) -> None:
    rig = Rig(tmp_path, [DONE, DONE])
    rig.session.run("finish")
    for text in ("scroll down", "do more"):
        with pytest.raises(VirtualInsanityError, match="completed"):
            rig.session.command(text)


# --- teardown --------------------------------------------------------------------------


@pytest.mark.parametrize("source", ["driver", "interface"])
def test_takeover_yields_then_cancel_releases(tmp_path: Path, source: str) -> None:
    def take(_count: int) -> None:
        if source == "driver":
            rig.host.user_moves_mouse()
        else:
            rig.session.yield_to_user()

    rig = Rig(tmp_path, [BOLD, DONE], DRIVE, hook=take)
    held = rig.session.run("click bold")
    assert (held.state, held.hold_reason) == (SessionState.PAUSED, "user_takeover")
    assert rig.host.actions == [] and not rig.host.closed
    rig.session.cancel()
    rig.assert_released()
    assert rig.telemetry().terminal_status == "canceled"


def test_resume_after_an_interface_takeover_continues(tmp_path: Path) -> None:
    rig = Rig(tmp_path, [BOLD, DONE], DRIVE)
    rig.session.yield_to_user()
    assert rig.session.run("click bold").state is SessionState.PAUSED
    assert rig.session.resume().state is SessionState.COMPLETED
    assert rig.clicked() == ["bold"]


def test_abort_releases_resources_during_a_model_call(tmp_path: Path) -> None:
    calling, release = threading.Event(), threading.Event()

    def slow(_count: int) -> None:
        calling.set()
        release.wait(10)

    rig = Rig(tmp_path, [BOLD, DONE], DRIVE, hook=slow)
    thread = threading.Thread(target=rig.session.run, args=("click bold",))
    thread.start()
    assert calling.wait(10)
    rig.session.abort()
    rig.assert_released()
    assert rig.session.state is SessionState.CANCELED
    release.set()
    thread.join(10)
    assert not thread.is_alive() and rig.host.actions == []
    assert rig.session.events[-1].type is LiveEventType.CANCELED


def test_failed_or_canceled_preparation_ends_the_session(tmp_path: Path) -> None:
    def fail() -> None:
        raise UnsupportedExecutionError("no browser", code="browser_isolation_blocked")

    rig = Rig(tmp_path / "a", [DONE], prepare=fail)
    result = rig.session.run("read")
    assert (result.state, result.error_code) == (SessionState.FAILED, "browser_isolation_blocked")
    rig.assert_released()

    rig = Rig(tmp_path / "b", [DONE], prepare=lambda: rig.session.cancel())
    assert rig.session.run("read").state is SessionState.CANCELED
    assert rig.provider.requests == []
    rig.assert_released()


# --- traces and scripts ----------------------------------------------------------------


def test_traces_carry_the_session_id_and_no_content(tmp_path: Path) -> None:
    script = [tool("host_type", node_id="body", text="private words"), tool("shell"), DONE]
    rig = Rig(tmp_path, script, session_id="live-correlation-1")
    rig.session.run("secret objective: private words")
    assert {event.run_id for event in rig.sink.events} == {"live-correlation-1"}
    assert {event.session_id for event in rig.session.events} == {"live-correlation-1"}
    names = [event.event_type.value for event in rig.sink.events]
    assert names[:2] == ["mission.started", "session.state"] and names[-1] == "mission.completed"
    text = "".join(event.model_dump_json() for event in rig.sink.events)
    assert not any(word in text for word in ("private words", "secret objective", "Note body"))
    report = rig.telemetry()
    assert report.authorization_denials == 1 and "unknown_tool" in report.failure_categories
    assert report.tool_calls[0].action_id == "act-0001"


def test_script_files_feed_the_factory(tmp_path: Path) -> None:
    path = tmp_path / "script.jsonl"
    line = {"kind": "finish", "answer": "hi", "disposition": "answer_produced"}
    path.write_text(json.dumps(line) + "\n\n", encoding="utf-8")
    provider = provider_from_settings(
        Settings(), provider_name="scripted", script=load_script(path)
    )
    request = ModelRequest(run_id="r", objective="o", timeout_seconds=1)
    assert provider.complete(request).answer == "hi"
    for bad in ("not json", "[1]", '{"kind":"other"}'):
        path.write_text(bad, encoding="utf-8")
        with pytest.raises(ConfigurationError):
            load_script(path)
    with pytest.raises(ConfigurationError):
        load_script(tmp_path / "missing.jsonl")


def test_an_empty_workspace_offers_no_file_readers_and_fits_halo(tmp_path: Path) -> None:
    session = Rig(tmp_path, []).session
    names = {card["tool_id"] for card in session._actuator.tools()}
    assert "host_click" in names and not names & {"csv_query", "pdf_extract", "image_ask"}
    assert len(names) + 1 <= MAX_TOOLS  # finish is added by the provider
