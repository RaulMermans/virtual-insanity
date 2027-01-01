"""Public live-session API: options, events, operator controls, and cleanup."""

from __future__ import annotations

import runpy
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from virtual_insanity import (
    ApprovalState,
    AutonomyMode,
    LiveEvent,
    LiveEventType,
    LiveSessionHandle,
    SessionState,
    VirtualInsanity,
    VirtualInsanityError,
    __version__,
)
from virtual_insanity.browser.session import launch_count
from virtual_insanity.core.live_session import ScreenCheck
from virtual_insanity.desktop.fake_host import FakeHostDriver, demo_desktop
from virtual_insanity.desktop.isolated_host import IsolatedHostDriver
from virtual_insanity.desktop.qualification import ActorQualification
from virtual_insanity.execution.policy import load_policy
from virtual_insanity.models.base import ModelCompletion, ModelProviderDescriptor, ModelRequest
from virtual_insanity.models.scripted import ScriptedProvider

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "evals/fixtures/browser/site"


def tool(tool_id: str, **arguments: Any) -> ModelCompletion:
    return ModelCompletion(
        kind="tool", provider="s", model_id="s", tool_id=tool_id, arguments=arguments
    )


DONE = ModelCompletion(
    kind="finish", provider="s", model_id="s", answer="ok", disposition="objective_completed"
)
SEND, BOLD = tool("host_click", node_id="send"), tool("host_click", node_id="bold")


class Hooked(ScriptedProvider):
    def __init__(self, script: list[ModelCompletion], hook: Callable[[], None]) -> None:
        super().__init__(script)
        self.requests: list[ModelRequest] = []
        self._hook = hook

    def complete(self, request: ModelRequest) -> ModelCompletion:
        self.requests.append(request)
        self._hook()
        return super().complete(request)


def create(
    script: list[ModelCompletion], *, host: FakeHostDriver | None = None, **options: Any
) -> tuple[LiveSessionHandle, FakeHostDriver]:
    host = host or demo_desktop()
    options.setdefault("autonomy_mode", "ask_risky")
    options.setdefault("provider", ScriptedProvider(script))
    return VirtualInsanity().create_live_session(host_driver=host, **options), host


def clicked(host: FakeHostDriver) -> list[str | None]:
    return [action.node_id for action in host.actions]


def test_events_can_be_answered_while_iterating() -> None:
    handle, host = create([SEND, BOLD, SEND, DONE])
    seen: list[LiveEvent] = []
    with handle:
        handle.start("send it")
        answers = [handle.decline, handle.approve]
        for event in handle.events():
            seen.append(event)
            if event.approval_id:
                state = answers.pop(0)(event.approval_id)
                assert state in {ApprovalState.DECLINED, ApprovalState.ACCEPTED}
    assert clicked(host) == ["bold", "send"] and host.closed
    assert [event.sequence for event in seen] == list(range(1, len(seen) + 1))
    assert seen[-1].type is LiveEventType.COMPLETED
    assert handle.done and handle.result().answer == "ok"
    report = handle.telemetry()
    assert report.run_id == handle.session_id
    assert (report.terminal_status, report.authorization_denials) == ("completed", 1)
    assert handle.events_since(len(seen) - 1) == [seen[-1]]


def test_the_default_mode_runs_and_launches_nothing() -> None:
    launches = launch_count()
    host = demo_desktop()
    engine = VirtualInsanity(provider=ScriptedProvider([BOLD, tool("browser_observe"), DONE]))
    with engine.create_live_session(host_driver=host, fixture_root=SITE) as handle:
        assert handle.mode is AutonomyMode.DRY_RUN
        handle.start("click bold")
        assert handle.wait(20).state is SessionState.COMPLETED
    assert host.actions == [] and launch_count() == launches


def test_workspace_artifacts_use_the_session_id() -> None:
    write = tool(
        "artifact_write", relative_path="note.txt", content="hello", content_type="text/plain"
    )
    engine = VirtualInsanity(provider=ScriptedProvider([write, DONE]))
    with engine.create_live_session(autonomy_mode="ask_risky", workspace_write=True) as handle:
        handle.start("write a note")
        handle.wait(20)
    assert engine.read_artifact(handle.session_id, "note.txt").as_text() == "hello"


def test_wait_returns_at_each_hold() -> None:
    handle, host = create([SEND, DONE])
    with handle:
        handle.start("send")
        held = handle.wait(20)
        assert held.state is SessionState.AWAITING_APPROVAL and held.approval_id
        with pytest.raises(VirtualInsanityError):
            handle.approve("wrong")
        with pytest.raises(VirtualInsanityError):
            handle.resume()
        handle.pause()
        handle.approve(held.approval_id)
        assert handle.wait(20).hold_reason == "paused"
        assert host.actions == []  # Held before acting, so the model proposes again.
        handle.cancel()
        assert handle.wait(20).state is SessionState.CANCELED
    assert host.closed


def test_steering_and_fast_commands_from_the_caller() -> None:
    called, release = threading.Event(), threading.Event()

    def hook() -> None:
        called.set()
        release.wait(10)

    provider = Hooked([BOLD, DONE], hook)
    handle, host = create([], provider=provider)
    with handle:
        handle.start("work")
        assert called.wait(10)
        assert handle.submit_input("scroll down") == "scroll_down"
        assert handle.submit_input("prefer short notes") is None
        handle.steer("be quick")
        release.set()
        assert handle.wait(20).state is SessionState.COMPLETED
    assert host.scroll_offset > 0
    assert "prefer short notes" in provider.requests[1].objective
    assert "be quick" in provider.requests[1].objective


def test_takeover_double_escape_and_restart_rules() -> None:
    handle, host = create([BOLD, DONE], autonomy_mode="drive")
    with pytest.raises(VirtualInsanityError):
        next(handle.events())
    with pytest.raises(VirtualInsanityError):
        handle.start(" ")
    handle.user_takeover()
    handle.start("click")
    assert handle.wait(20).hold_reason == "user_takeover"
    with pytest.raises(VirtualInsanityError):
        handle.start("again")
    assert not handle.register_escape_press()
    assert handle.register_escape_press()
    assert handle.result().hold_reason == "double_escape"
    assert host.closed and host.actions == []


def test_close_abandons_a_stuck_model_call() -> None:
    called, release = threading.Event(), threading.Event()

    def hook() -> None:
        called.set()
        release.wait(20)

    handle, host = create([], provider=Hooked([BOLD, DONE], hook))
    handle.start("work")
    assert called.wait(10)
    started = time.monotonic()
    handle.close(grace_seconds=0.1)
    assert time.monotonic() - started < 5
    assert host.closed and handle.state is SessionState.CANCELED
    release.set()
    handle.wait(10)
    assert host.actions == [] and list(handle.events())[-1].type is LiveEventType.CANCELED


def test_listener_errors_reach_the_caller() -> None:
    def broken(_event: LiveEvent) -> None:
        raise RuntimeError("listener failed")

    handle, host = create([BOLD, DONE], on_event=broken)
    handle.start("click")
    with pytest.raises(RuntimeError, match="listener failed"):
        handle.wait(20)
    assert host.closed


def test_a_listener_may_close_the_session() -> None:
    host = demo_desktop()
    box: list[LiveSessionHandle] = []

    def stop(event: LiveEvent) -> None:
        if event.type is LiveEventType.ACTION_PROPOSED:
            box[0].close()

    handle, _ = create([BOLD, DONE], host=host, on_event=stop)
    box.append(handle)
    handle.start("click")
    assert handle.wait(20).state is SessionState.CANCELED
    assert host.closed and host.actions == []


@pytest.mark.parametrize(
    ("options", "code"),
    [
        ({"autonomy_mode": "yolo"}, "mission_validation_error"),
        ({"browser_attachment": "cdp_attach", "fixture_root": SITE}, "mission_validation_error"),
        ({"browser_attachment": "other", "fixture_root": SITE}, "mission_validation_error"),
        (
            {"browser_attachment": "persistent_profile", "profile_dir": "/tmp/x"},
            "mission_validation_error",
        ),
        ({"fixture_root": "/nonexistent"}, "browser_isolation_blocked"),
        ({"excluded_domains": ["https://bank.example/x"]}, "mission_validation_error"),
        ({"input_paths": ["/nonexistent.csv"]}, "workspace_path_rejected"),
        ({"max_steps": 0}, "mission_validation_error"),
    ],
)
def test_invalid_options_are_refused_before_starting(options: dict[str, Any], code: str) -> None:
    with pytest.raises(VirtualInsanityError) as caught:
        create([DONE], **options)
    assert caught.value.code == code


def test_options_cannot_widen_the_policy() -> None:
    class RealDriver:
        """Stands in for a native adapter: anything that is not the in-memory fake."""

        def __init__(self) -> None:
            self.fake = demo_desktop()

        def __getattr__(self, name: str) -> Any:
            return getattr(self.fake, name)

    def attempt(policy_changes: dict[str, Any], **options: Any) -> LiveSessionHandle:
        policy = load_policy().model_copy(update=policy_changes)
        engine = VirtualInsanity(policy=policy, provider=ScriptedProvider([DONE]))
        return engine.create_live_session(**options)

    refused: list[tuple[dict[str, Any], dict[str, Any], str]] = [
        ({}, {"host_driver": RealDriver()}, "host_desktop_not_authorized"),
        ({"allow_non_dry_run": False}, {"autonomy_mode": "guide"}, "live_execution_blocked"),
        ({"allow_browser": False}, {"fixture_root": SITE}, "browser_not_authorized"),
        ({"allow_workspace_write": False}, {"workspace_write": True}, "authorization_error"),
    ]
    for changes, options, code in refused:
        with pytest.raises(VirtualInsanityError) as caught:
            attempt(changes, **options)
        assert caught.value.code == code
    attempt({"allow_host_desktop": True}, host_driver=RealDriver()).close()
    stricter = attempt({"autonomy_mode": AutonomyMode.GUIDE}, autonomy_mode="drive")
    assert stricter.mode is AutonomyMode.GUIDE
    stricter.close()
    visual = VirtualInsanity(profile="experimental-visual", provider=ScriptedProvider([DONE]))
    with pytest.raises(VirtualInsanityError, match="experimental-visual"):
        visual.create_live_session()
    with pytest.raises(VirtualInsanityError, match="provider"):
        VirtualInsanity().create_live_session()


def test_excluded_apps_are_added_to_the_policy() -> None:
    handle, host = create([BOLD, DONE], autonomy_mode="drive", excluded_apps=["Notes"])
    with handle:
        handle.start("click bold")
        handle.wait(20)
    codes = [event.code for event in handle.events() if event.type == "action_proposed"]
    assert codes == ["excluded_app"] and host.actions == []


def test_a_forgotten_session_is_closed_at_exit() -> None:
    code = """
from virtual_insanity import VirtualInsanity
from virtual_insanity.desktop.fake_host import FakeHostDriver, demo_desktop
from virtual_insanity.models.scripted import ScriptedProvider
class Loud(FakeHostDriver):
    def close(self): print("released"); super().close()
demo = demo_desktop()
engine = VirtualInsanity(provider=ScriptedProvider([]))
handle = engine.create_live_session(host_driver=Loud(demo.windows, demo.nodes))
handle.user_takeover(); handle.start("work"); print(handle.wait().state.value)
"""
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=60, check=False
    )
    assert result.stdout.split() == ["paused", "released"], result.stderr


def test_the_example_runs(capsys: pytest.CaptureFixture[str]) -> None:
    runpy.run_path(str(ROOT / "examples/sdk_09_live_session.py"), run_name="__main__")
    assert "state=completed verification=unverified" in capsys.readouterr().out


def test_a_scripts_only_driver_refuses_every_real_model(tmp_path: Path) -> None:
    """No actor is qualified, so the isolated desktop driver must not reach one."""

    class Actor:
        def describe(self) -> None: ...
        def complete(self, request: ModelRequest) -> None: ...

    driver = IsolatedHostDriver()
    allowed = load_policy().model_copy(update={"allow_host_desktop": True})
    engine = VirtualInsanity(provider=Actor(), data_dir=tmp_path, policy=allowed)  # type: ignore[arg-type]
    with pytest.raises(VirtualInsanityError, match="scripts only"):
        engine.create_live_session(host_driver=driver)


def test_only_the_exact_qualified_setup_opens_the_isolated_driver(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    image = "sha256:" + "a" * 64
    monkeypatch.setattr(IsolatedHostDriver, "image_id", staticmethod(lambda: image))

    class Actor:
        def describe(self) -> ModelProviderDescriptor:
            return ModelProviderDescriptor(
                configured=True, operational=True, provider="p", model_id="m", digest="d" * 12
            )

        def complete(self, request: ModelRequest) -> None: ...

    allowed = load_policy().model_copy(update={"allow_host_desktop": True})
    engine = VirtualInsanity(provider=Actor(), data_dir=tmp_path, policy=allowed)  # type: ignore[arg-type]
    good = ActorQualification(
        provider="p",
        model_id="m",
        model_digest="d" * 12,
        runtime_version=__version__,
        driver="isolated",
        driver_image=image,
        evidence=("result.json",),
    )
    options = {
        "host_driver": IsolatedHostDriver(),
        "autonomy_mode": "ask_risky",
        "expect_screen": [ScreenCheck(label="Name", value="Ada")],
        "qualification": good,
    }
    engine.create_live_session(**options).close()  # type: ignore[arg-type]

    class Native(FakeHostDriver):
        scripted_only = True

    wrong = [
        {"expect_screen": ()},
        {"autonomy_mode": "drive"},
        {"host_driver": Native([])},
        {"qualification": None},
        *(
            {"qualification": good.model_copy(update=change)}
            for change in (
                {"provider": "q"},
                {"model_id": "n"},
                {"model_digest": "e" * 12},
                {"runtime_version": "0"},
                {"driver_image": "sha256:" + "b" * 64},
            )
        ),
    ]
    for change in wrong:
        with pytest.raises(VirtualInsanityError, match="scripts only"):
            engine.create_live_session(**{**options, **change})  # type: ignore[arg-type]
