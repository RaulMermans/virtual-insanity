"""The portal driver against a real GNOME session without a screen, inside a container.

The container has no network and no link to the operator's desktop. A script plays the operator.
The form's own journal decides what happened. Passing here does not qualify the operator's own
desktop: that needs the operator, real monitors, and real applications.
"""

from __future__ import annotations

import io
import json
import subprocess
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from virtual_insanity.core.errors import AuthorizationError, ToolError
from virtual_insanity.desktop.host_driver import (
    AccessibilityNode,
    HostAction,
    HostActionKind,
    HostActuator,
)
from virtual_insanity.desktop.portal_host import PortalHostDriver
from virtual_insanity.execution.autonomy import AutonomyMode, decide, issue_permit
from virtual_insanity.execution.policy import ExecutionPolicy, load_policy

IMAGE = "virtual-insanity-desktop:wayland-s12.1"  # workers/desktop/Dockerfile.wayland
ROOT = Path(__file__).resolve().parents[2]
ENV = {
    "XDG_RUNTIME_DIR": "/tmp/rt",
    "HOME": "/tmp/h",
    "XDG_CURRENT_DESKTOP": "GNOME",
    "XDG_SESSION_TYPE": "wayland",
    "DBUS_SESSION_BUS_ADDRESS": "unix:path=/tmp/rt/bus",
    "WAYLAND_DISPLAY": "wayland-0",
    "LIBGL_ALWAYS_SOFTWARE": "1",
    "GSK_RENDERER": "cairo",
}


def image_built() -> bool:
    try:
        command = ["docker", "image", "inspect", IMAGE]
        return subprocess.run(command, capture_output=True, check=False).returncode == 0
    except FileNotFoundError:
        return False


pytestmark = pytest.mark.skipif(
    not image_built(), reason="the Wayland test image is not built on this machine"
)


class Session:
    def __init__(self, scale: str, size: str, second: str = "") -> None:
        self.name = f"vi-wayland-{uuid.uuid4().hex[:8]}"
        values = {**ENV, "VI_SCALE": scale, "VI_SIZE": size, "VI_SECOND": second}
        command = ["docker", "run", "-d", "--rm", "--name", self.name, "--network", "none"]
        command += ["--cap-drop", "ALL", "--security-opt", "no-new-privileges:true", "--read-only"]
        command += ["--tmpfs", "/tmp:size=256m,mode=1777,exec", "--tmpfs", "/run"]
        command += ["--memory", "2g", "--cpus", "4", "--pids-limit", "400"]
        command += ["-v", f"{ROOT / 'workers/desktop/apps'}:/w/apps:ro"]
        command += ["-v", f"{ROOT / 'tests/integration/wayland'}:/w/test:ro"]
        for key, value in values.items():
            command += ["-e", f"{key}={value}"]
        subprocess.run([*command, IMAGE, "sh", "/w/test/session.sh"], check=True, timeout=60)
        end = time.monotonic() + 60
        while self.run("test", "-e", "/tmp/ready").returncode != 0:
            if time.monotonic() > end:
                self.close()
                raise RuntimeError("the GNOME session did not start")
            time.sleep(0.3)

    def run(self, *command: str) -> subprocess.CompletedProcess[bytes]:
        command = ("docker", "exec", self.name, *command)
        return subprocess.run(command, capture_output=True, check=False, timeout=90)

    def operator(self, what: str) -> threading.Thread:
        """Starts the stand-in operator. Join it to know that it is done."""

        def play() -> None:
            done = self.run("python3", "/w/test/stand_in.py", what)
            assert done.returncode == 0, done.stderr.decode()[-500:]

        thread = threading.Thread(target=play)
        thread.start()
        return thread

    def driver(self) -> PortalHostDriver:
        helper = ["docker", "exec", "-i", self.name, "python3", "/w/apps/portal_screen.py"]
        return PortalHostDriver(app="Form", command=helper)

    def opened(self, how: str = "share") -> PortalHostDriver:
        found = self.driver()
        operator = self.operator(how)
        found.start(consent_seconds=40)
        operator.join()
        return found

    def journal(self) -> dict[str, Any]:
        return dict(json.loads(self.run("cat", "/tmp/vi-journal-Form.json").stdout))

    def close(self) -> None:
        subprocess.run(["docker", "rm", "-f", self.name], capture_output=True, check=False)


@pytest.fixture
def start() -> Iterator[Callable[..., Session]]:
    made: list[Session] = []

    def begin(*args: str) -> Session:
        made.append(Session(*args))
        return made[-1]

    yield begin
    for session in made:
        session.close()


def policy(*excluded: str) -> ExecutionPolicy:
    allowed = {"allow_host_desktop": True, "allow_non_dry_run": True}
    return load_policy().model_copy(update={**allowed, "excluded_apps": tuple(excluded)})


def nodes(driver: PortalHostDriver) -> dict[str, AccessibilityNode]:
    found: dict[str, AccessibilityNode] = {}
    for node in driver.get_accessibility_tree(lambda _: False):
        found.setdefault(node.label, node)
    return found


def act(driver: PortalHostDriver, tool_id: str, **args: Any) -> dict[str, Any]:
    """One scripted action through the real policy, permit, and actuator."""

    actuator, mode = HostActuator(driver, policy()), AutonomyMode.DRIVE
    actuator.view()
    action = replace(actuator.describe(tool_id, args), has_source=True)  # As a session would.
    decide(action, policy(), mode)
    return actuator.perform(action, issue_permit(action, policy(), mode, approved=True))


@pytest.mark.parametrize(
    ("scale", "size", "second"),
    [
        ("1", "1280x800", ""),
        ("1.5", "1920x1200", ""),
        ("2", "2560x1600", ""),
        ("1", "1280x800", "1280x800"),
    ],
    ids=["100%", "150%", "200%", "two-monitors"],
)
def test_input_lands_where_the_picture_shows(
    start: Callable[..., Session], scale: str, size: str, second: str
) -> None:
    session = start(scale, size, second)
    driver = session.opened()
    frame = driver.capture_frame(lambda _: False)
    picture = Image.open(io.BytesIO(frame.image))
    found = nodes(driver)
    left, top, width, height = found["Mark"].bounds
    factor = picture.width / frame.width
    pixel = (int((left + width / 2) * factor), int((top + height / 2) * factor))
    assert picture.getpixel(pixel) == (0x1C, 0x7E, 0xD6)  # The blue mark is really there.

    act(driver, "host_click", node_id=found["Mark"].node_id)
    act(driver, "host_type", node_id=found["City"].node_id, text="Turin; 4,2%")
    act(driver, "host_click", node_id=found["Save"].node_id)
    journal = session.journal()
    assert journal["events"] == ["Mark", "Save"]
    assert journal["values"] == {"name": "", "city": "Turin; 4,2%", "secret": "demo"}
    assert nodes(driver)["City"].value == "Turin; 4,2%"
    assert [item.outcome for item in driver.receipts] == ["performed"] * 3
    # This keyboard layout has no such letter: the portal accepts it and nothing arrives.
    with pytest.raises(ToolError, match="exactly the text"):
        act(driver, "host_type", node_id=found["Name"].node_id, text="Peña")
    assert driver.receipts[-1].outcome == "failed"
    driver.close()


def test_the_operator_decides(start: Callable[..., Session]) -> None:
    session = start("1", "1280x800")
    refused = session.driver()
    operator = session.operator("cancel")
    with pytest.raises(ToolError) as caught:
        refused.start(consent_seconds=40)
    assert caught.value.code == "host_desktop_not_authorized"
    operator.join()

    viewing = session.opened("view")
    save = nodes(viewing)["Save"].node_id
    with pytest.raises(AuthorizationError):
        act(viewing, "host_click", node_id=save)
    assert session.journal()["events"] == []
    viewing.close()


def test_the_operator_stays_in_charge(start: Callable[..., Session]) -> None:
    session = start("1", "1280x800")
    driver = session.opened()
    found = nodes(driver)
    act(driver, "host_click", node_id=found["Mark"].node_id)
    assert not driver.detect_user_takeover()
    with pytest.raises(AuthorizationError):
        HostActuator(driver, policy("Form")).capture()
    with pytest.raises(AuthorizationError):  # Policy: nothing known is at that point.
        act(driver, "host_click", x=1270, y=790)
    save = HostActuator(driver, policy()).describe("host_click", {"node_id": found["Save"].node_id})
    permit = issue_permit(save, policy(), AutonomyMode.DRIVE, approved=True)
    with pytest.raises(ToolError, match="outside"):  # And the driver itself.
        driver.perform_action(HostAction(kind=HostActionKind.CLICK, point=(1270, 790)), permit)

    # The operator moves the mouse while the driver is typing.
    touching = session.operator("touch")
    with pytest.raises(ToolError) as caught:
        for _ in range(20):
            act(driver, "host_type", node_id=found["Name"].node_id, text="x" * 400)
    assert caught.value.code == "user_takeover"
    touching.join()
    typed = session.journal()["values"]["name"]

    # Another window comes to the front: keys would go there.
    opened = ["sh", "-c", "GDK_BACKEND=wayland python3 /w/apps/host_form.py vault & sleep 3"]
    session.run(*opened)
    with pytest.raises(ToolError, match="in front"):
        act(driver, "host_key", key="Tab")
    session.run("pkill", "-f", "host_form.py vault")
    time.sleep(1)

    # The operator ends the sharing from the top bar.
    session.operator("stop").join()
    with pytest.raises(ToolError) as caught:
        driver.active_window()
    assert caught.value.code == "operation_cancelled"
    driver.close()
    assert session.journal()["values"]["name"] == typed


def test_an_emergency_stop_ends_the_sharing(start: Callable[..., Session]) -> None:
    session = start("1", "1280x800")
    driver = session.opened()
    name = nodes(driver)["Name"].node_id
    failed: list[ToolError] = []

    def type_long() -> None:
        try:
            act(driver, "host_type", node_id=name, text="x" * 480)
        except ToolError as exc:
            failed.append(exc)

    typing = threading.Thread(target=type_long)
    typing.start()
    while not session.journal()["values"]["name"]:
        time.sleep(0.05)
    pressed = time.monotonic()
    driver.emergency_stop()
    assert time.monotonic() - pressed < 5
    typing.join(20)
    typed = session.journal()["values"]["name"]
    time.sleep(0.5)
    assert failed and 0 < len(typed) < 480
    assert session.journal()["values"]["name"] == typed
