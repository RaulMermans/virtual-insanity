"""The host-driver contract on a throwaway display, driven by scripts only.

No model runs here. These tests prepare Sprint 12; they do not qualify a native driver. The
app's own journal decides what happened, not the driver.
"""

from __future__ import annotations

import io
import subprocess
import threading
import time
from collections.abc import Iterator
from typing import Any

import pytest
from PIL import Image

from virtual_insanity import VirtualInsanity
from virtual_insanity.core.errors import AuthorizationError, ToolError
from virtual_insanity.core.live_session import ScreenCheck, SessionState
from virtual_insanity.desktop.host_driver import HostActuator
from virtual_insanity.desktop.isolated_host import SCALES, IsolatedHostDriver
from virtual_insanity.desktop.session import image_present
from virtual_insanity.execution.autonomy import AutonomyMode, decide, issue_permit
from virtual_insanity.execution.policy import ExecutionPolicy, load_policy
from virtual_insanity.models.base import ModelCompletion
from virtual_insanity.models.scripted import ScriptedProvider

pytestmark = pytest.mark.skipif(
    not image_present(), reason="the isolated desktop image is not built on this machine"
)


def policy(*excluded: str) -> ExecutionPolicy:
    return load_policy().model_copy(
        update={
            "allow_host_desktop": True,
            "allow_non_dry_run": True,
            "excluded_apps": tuple(excluded),
        }
    )


@pytest.fixture(params=SCALES)
def driver(request: pytest.FixtureRequest) -> Iterator[IsolatedHostDriver]:
    found = IsolatedHostDriver(scale=request.param)
    found.start()
    yield found
    found.close()


@pytest.fixture
def small() -> Iterator[IsolatedHostDriver]:
    found = IsolatedHostDriver()
    found.start()
    yield found
    found.close()


def act(driver: IsolatedHostDriver, tool_id: str, **arguments: Any) -> dict[str, Any]:
    """One scripted action through the real policy, permit, and actuator."""

    rules = policy()
    actuator = HostActuator(driver, rules)
    actuator.view()
    action = actuator.describe(tool_id, arguments)
    mode = AutonomyMode.DRIVE
    decide(action, rules, mode)
    return actuator.perform(action, issue_permit(action, rules, mode, approved=True))


def test_input_lands_on_its_target_at_every_scale(driver: IsolatedHostDriver) -> None:
    frame = driver.capture_frame(lambda _: False)
    assert (frame.width, frame.height) == (1280, 800)
    picture = Image.open(io.BytesIO(frame.image)).convert("RGB")
    assert picture.size == driver.pixel_size
    nodes = {node.node_id: node for node in driver.get_accessibility_tree(lambda _: False)}
    # The tree and the pixels must agree on where a control is: "Mark" is a small blue square.
    left, top, width, height = nodes["tiny"].bounds
    middle = driver.to_pixels((left + width // 2, top + height // 2))
    assert picture.getpixel(middle) == (0x1C, 0x7E, 0xD6)

    assert act(driver, "host_click", node_id="tiny")["changed"] is True
    assert driver.journal()["status"] == "mark pressed"
    act(driver, "host_click", x=left + width // 2, y=top + height // 2)
    clicks = [item for item in driver.journal()["events"] if item["event"].startswith("click")]
    assert len(clicks) == 2 and clicks[0]["at"] == clicks[1]["at"] == list(middle)

    act(driver, "host_type", node_id="city", text="Turin; $(id) 4,2%")
    assert driver.journal()["values"] == {"name": "", "city": "Turin; $(id) 4,2%"}

    receipt = driver.receipts[-1]
    assert receipt.outcome == "performed" and receipt.window_id == "form"
    assert receipt.before_sha256 != receipt.after_sha256 and receipt.characters_sent == 17
    assert "Turin" not in receipt.model_dump_json()


def test_a_scripted_session_is_verified_independently(small: IsolatedHostDriver, tmp_path) -> None:
    def step(tool_id: str, **arguments: Any) -> ModelCompletion:
        return ModelCompletion(
            kind="tool", provider="s", model_id="s", tool_id=tool_id, arguments=arguments
        )

    script = [
        step("host_type", node_id="name", text="Ada"),
        step("host_click", node_id="save"),
        ModelCompletion(
            kind="finish", provider="s", model_id="s", answer="", disposition="answer_produced"
        ),
    ]
    engine = VirtualInsanity(provider=ScriptedProvider(script), data_dir=tmp_path, policy=policy())
    with engine.create_live_session(
        autonomy_mode="drive",
        host_driver=small,
        expect_screen=[
            ScreenCheck(label="Name", value="Ada"),
            ScreenCheck(label="Status", value="save pressed"),
        ],
    ) as session:
        session.start("Set Name to Ada and save.")
        for event in session.events():
            if event.approval_id:
                session.approve(event.approval_id)
        result = session.result()
    assert result.state is SessionState.COMPLETED and result.verification_status == "verified"
    gone = subprocess.run(["docker", "inspect", small.container], capture_output=True, check=False)
    assert gone.returncode != 0


def test_emergency_stop_interrupts_typing_and_is_final(small: IsolatedHostDriver) -> None:
    failed: list[ToolError] = []

    def type_long() -> None:
        try:
            act(small, "host_type", node_id="name", text="x" * 480)
        except ToolError as exc:
            failed.append(exc)

    worker = threading.Thread(target=type_long)
    worker.start()
    deadline = time.monotonic() + 15
    while not small.journal()["values"]["name"] and time.monotonic() < deadline:
        time.sleep(0.02)
    pressed = time.monotonic()
    small.emergency_stop()
    worker.join(10)
    assert time.monotonic() - pressed < 5
    assert [exc.code for exc in failed] == ["operation_cancelled"]
    typed = small.journal()["values"]["name"]
    time.sleep(0.5)
    assert 0 < len(typed) < 480 and small.journal()["values"]["name"] == typed
    assert small.receipts[-1].outcome == "stopped"
    before = small.journal()
    with pytest.raises(ToolError):
        act(small, "host_click", node_id="save")
    assert small.journal()["status"] == before["status"]


def test_windows_takeover_and_isolation(small: IsolatedHostDriver) -> None:
    frame = small.capture_frame(lambda window: window.app == "Vault")
    assert frame.image == b"" and frame.masked_window_ids == {"vault"}
    assert small.active_window().app == "Form"

    act(small, "host_focus_app", app="Vault")
    assert small.active_window().app == "Vault"
    with pytest.raises(AuthorizationError):
        HostActuator(small, policy("Vault")).capture()
    act(small, "host_focus_app", app="Form")

    assert not small.detect_user_takeover()
    subprocess.run(
        ["docker", "exec", small.container, "xdotool", "mousemove", "5", "5"], check=True
    )
    assert small.detect_user_takeover() and not small.detect_user_takeover()

    inspect = "{{.HostConfig.NetworkMode}} {{.HostConfig.ReadonlyRootfs}} {{len .Mounts}}"
    seen = subprocess.run(
        ["docker", "inspect", "-f", inspect, small.container],
        capture_output=True,
        text=True,
        check=True,
    )
    assert seen.stdout.split() == ["none", "true", "0"]
