"""The host-driver contract on a throwaway display, driven by scripts only.

The applications do not help the driver: windows come from the X server and controls from the
accessibility bus. The form's own journal, or the pixels, decide what happened.
"""

from __future__ import annotations

import io
import subprocess
import threading
import time
from collections.abc import Iterator
from dataclasses import replace
from typing import Any

import pytest
from PIL import Image

from virtual_insanity import VirtualInsanity
from virtual_insanity.core.errors import AuthorizationError, ToolError
from virtual_insanity.core.live_session import ScreenCheck, SessionState
from virtual_insanity.desktop.host_driver import AccessibilityNode, HostActuator
from virtual_insanity.desktop.isolated_host import SCALES, IsolatedHostDriver
from virtual_insanity.desktop.worker import HOST_IMAGE_NAME
from virtual_insanity.execution.autonomy import AutonomyMode, decide, issue_permit
from virtual_insanity.execution.policy import ExecutionPolicy, load_policy
from virtual_insanity.models.base import ModelCompletion
from virtual_insanity.models.scripted import ScriptedProvider

MARK, VAULT = (0x1C, 0x7E, 0xD6), (0xFF, 0x00, 0xFF)


def image_built() -> bool:
    try:
        found = subprocess.run(
            ["docker", "image", "inspect", HOST_IMAGE_NAME], capture_output=True, check=False
        )
    except FileNotFoundError:
        return False
    return found.returncode == 0


pytestmark = pytest.mark.skipif(
    not image_built(), reason="the host-driver image is not built on this machine"
)


def policy(*excluded: str) -> ExecutionPolicy:
    return load_policy().model_copy(
        update={
            "allow_host_desktop": True,
            "allow_non_dry_run": True,
            "excluded_apps": tuple(excluded),
        }
    )


def opened(scale: float, *apps: str) -> Iterator[IsolatedHostDriver]:
    found = IsolatedHostDriver(scale=scale, apps=apps)
    found.start()
    yield found
    found.close()


@pytest.fixture(
    params=[(scale, app) for scale in SCALES for app in ("form3", "form4")],
    ids=lambda item: f"{item[1]}-{item[0]}",
)
def driver(request: pytest.FixtureRequest) -> Iterator[IsolatedHostDriver]:
    yield from opened(request.param[0], request.param[1], "vault")


@pytest.fixture
def small() -> Iterator[IsolatedHostDriver]:
    yield from opened(1.0, "form3", "vault")


@pytest.fixture
def editor() -> Iterator[IsolatedHostDriver]:
    yield from opened(1.0, "mousepad")


def nodes(driver: IsolatedHostDriver) -> dict[str, AccessibilityNode]:
    """By label. GTK 4 lists the caption of a button too, after the button: the first one wins."""

    found: dict[str, AccessibilityNode] = {}
    for node in driver.get_accessibility_tree(lambda _: False):
        found.setdefault(node.label, node)
    return found


def act(
    driver: IsolatedHostDriver, tool_id: str, *, rules: ExecutionPolicy | None = None, **args: Any
) -> dict[str, Any]:
    """One scripted action through the real policy, permit, and actuator."""

    rules = rules or policy()
    actuator = HostActuator(driver, rules)
    actuator.view()
    action = replace(actuator.describe(tool_id, args), has_source=True)  # As a session would.
    mode = AutonomyMode.DRIVE
    decide(action, rules, mode)
    return actuator.perform(action, issue_permit(action, rules, mode, approved=True))


def box_of(image: bytes, colour: tuple[int, int, int]) -> tuple[int, int, int, int] | None:
    """Where a colour is in the picture: the truth that no driver reading is used for."""

    picture = Image.open(io.BytesIO(image)).convert("RGB")
    flat = [0] * 768
    for channel, value in enumerate(colour):
        flat[channel * 256 + value] = 255
    bands = picture.point(flat).split()
    both = Image.composite(bands[1], Image.new("L", picture.size), bands[0])
    return Image.composite(bands[2], Image.new("L", picture.size), both).getbbox()


def test_positions_match_the_pixels_and_input_arrives(driver: IsolatedHostDriver) -> None:
    frame = driver.capture_frame(lambda _: False)
    assert (frame.width, frame.height) == (1280, 800)
    assert Image.open(io.BytesIO(frame.image)).size == driver.pixel_size
    found = nodes(driver)
    left, top, width, height = found["Mark"].bounds
    seen = box_of(frame.image, MARK)
    assert seen is not None
    x, y = driver.to_pixels((left + width // 2, top + height // 2))
    # The middle the driver would click, against the middle of the blue square on screen.
    assert abs(x - (seen[0] + seen[2]) / 2) <= 2 * driver.scale
    assert abs(y - (seen[1] + seen[3]) / 2) <= 2 * driver.scale

    assert act(driver, "host_click", node_id=found["Mark"].node_id)["changed"] is True
    act(driver, "host_click", x=left + width // 2, y=top + height // 2)
    act(driver, "host_type", node_id=found["City"].node_id, text="Turin; $(id) 4,2%")
    act(driver, "host_click", node_id=found["Save"].node_id)
    journal = driver.journal()
    assert journal["events"] == ["Mark", "Mark", "Save"]
    assert journal["values"] == {"name": "", "city": "Turin; $(id) 4,2%", "secret": "demo"}

    receipt = driver.receipts[2]
    assert receipt.outcome == "performed" and receipt.window_id == found["City"].window_id
    assert receipt.before_sha256 != receipt.after_sha256 and receipt.characters_sent == 17
    assert "Turin" not in receipt.model_dump_json()


def test_only_the_excluded_window_is_blacked_out(driver: IsolatedHostDriver) -> None:
    def hide(window: Any) -> bool:
        return bool(window.app == "Vault")

    # Put the form partly over the vault, so the edge of the mask matters too.
    form = driver.active_window().window_id
    spot = [str(round(part * driver.scale)) for part in (400, 60)]
    driver._exec("xdotool", "windowmove", form, *spot)
    time.sleep(0.3)
    plain = Image.open(io.BytesIO(driver.capture_frame(lambda _: False).image)).convert("RGB")
    frame = driver.capture_frame(hide)
    masked = Image.open(io.BytesIO(frame.image)).convert("RGB")
    vault = next(window for window in frame.windows if window.app == "Vault")
    assert frame.masked_window_ids == {vault.window_id}
    assert box_of(frame.image, VAULT) is None and box_of(frame.image, MARK) is not None
    # Everything that differs lies inside the vault, and nothing of the form was touched.
    width, height = plain.size
    a, b = plain.load(), masked.load()
    assert a is not None and b is not None
    left, top, w, h = (part * driver.scale for part in vault.bounds)
    shape = next(window for window in frame.windows if window.app == "Form").bounds
    fx, fy, fw, fh = (part * driver.scale for part in shape)
    for x in range(0, width, 3):
        for y in range(0, height, 3):
            if a[x, y] != b[x, y]:
                assert left - 2 <= x <= left + w + 2 and top - 2 <= y <= top + h + 2
                assert not (fx + 2 < x < fx + fw - 2 and fy + 2 < y < fy + fh - 2)


def test_an_unmodified_editor_works(editor: IsolatedHostDriver) -> None:
    def page() -> AccessibilityNode:
        found = editor.get_accessibility_tree(lambda _: False)
        return next(node for node in found if node.role == "textbox")

    act(editor, "host_type", node_id=page().node_id, text="Plain text, 100%.")
    assert page().value == "Plain text, 100%." and page().app == "Mousepad"
    # An open menu is a window of its own, so a control of the editor below it is covered.
    windows = len(editor.capture_frame(lambda _: False).windows)
    act(editor, "host_click", node_id=nodes(editor)["File"].node_id)
    assert len(editor.capture_frame(lambda _: False).windows) == windows + 1


@pytest.mark.parametrize("scale", SCALES)
def test_a_menu_of_the_editor_saves_the_file(scale: float) -> None:
    for driver in opened(scale, "note"):
        page = next(
            n for n in driver.get_accessibility_tree(lambda _: False) if n.role == "textbox"
        )
        act(driver, "host_type", node_id=page.node_id, text="Meeting at 10")
        assert driver.note() == ""
        act(driver, "host_click", node_id=nodes(driver)["File"].node_id)
        act(driver, "host_click", node_id=nodes(driver)["Save"].node_id)
        assert driver.note().strip() == "Meeting at 10"


def test_a_control_without_a_sound_position_cannot_be_used(small: IsolatedHostDriver) -> None:
    """A toolkit whose window size does not match the X server gives no clickable control."""

    source = small._exec("cat", "/tmp/host_screen.py").replace(
        b"def place(frame, window):\n", b"def place(frame, window):\n    frame.width += 40\n"
    )
    small._exec("sh", "-c", "cat > /tmp/host_screen.py", stdin=source)
    assert small._reader is not None
    small._reader.kill()
    small._reader.wait()
    found = nodes(small)
    assert found and not any(node.interactive for node in found.values())
    with pytest.raises(ToolError, match="not interactive"):
        act(small, "host_click", node_id=found["Save"].node_id)
    assert small.journal()["events"] == [] and not small.receipts


def completion(tool_id: str, **arguments: Any) -> ModelCompletion:
    return ModelCompletion(
        kind="tool", provider="s", model_id="s", tool_id=tool_id, arguments=arguments
    )


def test_a_scripted_session_is_verified_independently(small: IsolatedHostDriver, tmp_path) -> None:
    found = nodes(small)
    script = [
        completion("host_type", node_id=found["Name"].node_id, text="Ada"),
        completion("host_click", node_id=found["Save"].node_id),
        ModelCompletion(
            kind="finish", provider="s", model_id="s", answer="", disposition="answer_produced"
        ),
    ]
    engine = VirtualInsanity(provider=ScriptedProvider(script), data_dir=tmp_path, policy=policy())
    with engine.create_live_session(
        autonomy_mode="drive",
        host_driver=small,
        expect_screen=[ScreenCheck(label="Name", value="Ada")],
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
    name = nodes(small)["Name"].node_id

    def type_long() -> None:
        try:
            act(small, "host_type", node_id=name, text="x" * 480)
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
    with pytest.raises(ToolError):
        act(small, "host_click", node_id=nodes(small)["Save"].node_id)
    assert small.journal()["events"] == []


def test_takeover_exclusion_and_isolation(small: IsolatedHostDriver) -> None:
    act(small, "host_focus_app", app="Vault")
    assert small.active_window().app == "Vault"
    with pytest.raises(AuthorizationError):
        HostActuator(small, policy("Vault")).capture()
    act(small, "host_focus_app", app="Form")

    # The driver's own input is not the operator's; a key or a pointer move by others is.
    assert not small.detect_user_takeover()
    for command in (["mousemove", "5", "5"], ["key", "a"]):
        subprocess.run(["docker", "exec", small.container, "xdotool", *command], check=True)
        assert small.detect_user_takeover() and not small.detect_user_takeover()

    inspect = "{{.HostConfig.NetworkMode}} {{.HostConfig.ReadonlyRootfs}} {{len .Mounts}}"
    seen = subprocess.run(
        ["docker", "inspect", "-f", inspect, small.container],
        capture_output=True,
        text=True,
        check=True,
    )
    assert seen.stdout.split() == ["none", "true", "0"]
