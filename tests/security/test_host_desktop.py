"""Live session, policy, and the fake host desktop, end to end."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from virtual_insanity.core.errors import AuthorizationError, ToolError
from virtual_insanity.core.live_session import LiveEventType, LiveSession, SessionState
from virtual_insanity.desktop.fake_host import FakeHostDriver
from virtual_insanity.desktop.host_driver import (
    AccessibilityNode,
    HostActionKind,
    HostActuator,
    HostWindow,
    OverlayKind,
    native_host_driver,
)
from virtual_insanity.execution.autonomy import (
    REDACTED,
    UNSOURCED,
    ApprovalDecision,
    AutonomyMode,
    RiskLevel,
    decide,
    issue_permit,
)
from virtual_insanity.execution.policy import ExecutionPolicy, load_policy
from virtual_insanity.models.base import ModelCompletion, ModelRequest
from virtual_insanity.models.scripted import ScriptedProvider
from virtual_insanity.observability.local_sink import MemorySink

POLICY = load_policy().model_copy(update={"allow_host_desktop": True})
SECRET = "correct horse battery"


def window(app: str, *, private: bool = False, bounds: Any = (0, 0, 800, 600)) -> HostWindow:
    return HostWindow(
        window_id=f"w-{app}", app=app, title=f"{app} title", bounds=bounds, private=private
    )


def node(node_id: str, role: str, label: str, top: int, **extra: Any) -> AccessibilityNode:
    return AccessibilityNode(
        node_id=node_id,
        window_id=extra.pop("window_id", "w-Notes"),
        app=extra.pop("app", "Notes"),
        role=role,
        label=label,
        bounds=(100, top, 200, 40),
        interactive=True,
        **extra,
    )


def desktop(*front: HostWindow, **options: Any) -> FakeHostDriver:
    return FakeHostDriver(
        windows=[*front, window("Notes"), window("Bitwarden", bounds=(900, 0, 300, 600))],
        nodes=[
            node("bold", "button", "Bold", 100),
            node("body", "textbox", "Note body", 200, value="hello"),
            node("send", "button", "Send", 300),
            node("pw", "textbox", "Password", 400, value=SECRET),
            node("vault", "button", "Vault row", 100, window_id="w-Bitwarden", app="Bitwarden"),
        ],
        on_click={"bold": lambda fake: fake.update_node("body", value="**hello**")},
        **options,
    )


def tool(tool_id: str, **arguments: Any) -> ModelCompletion:
    return ModelCompletion(
        kind="tool", provider="s", model_id="s", tool_id=tool_id, arguments=arguments
    )


DONE = ModelCompletion(
    kind="finish", provider="s", model_id="s", answer="ok", disposition="objective_completed"
)


class Provider(ScriptedProvider):
    def __init__(
        self, script: list[ModelCompletion], hook: Callable[[int], None] | None = None
    ) -> None:
        super().__init__(script)
        self.requests: list[ModelRequest] = []
        self._hook = hook

    def complete(self, request: ModelRequest) -> ModelCompletion:
        self.requests.append(request)
        if self._hook is not None:
            self._hook(len(self.requests))
        return super().complete(request)


def start(
    fake: FakeHostDriver,
    script: list[ModelCompletion],
    mode: AutonomyMode = AutonomyMode.DRIVE,
    *,
    policy: ExecutionPolicy = POLICY,
    hook: Callable[[int], None] | None = None,
    **options: Any,
) -> tuple[LiveSession, Provider]:
    provider = Provider(script, hook)
    actuator = HostActuator(fake, policy)
    return LiveSession(
        provider=provider, actuator=actuator, policy=policy, mode=mode, **options
    ), provider


def errors(session: LiveSession) -> list[str | None]:
    return [
        event.code
        for event in session.events
        if event.type in {LiveEventType.STEP_COMPLETED, LiveEventType.ACTION_PROPOSED}
        and event.code
    ]


# --- happy path ------------------------------------------------------------------------


def test_click_and_type_through_accessibility_nodes_without_coordinates() -> None:
    fake = desktop()
    session, provider = start(
        fake,
        [tool("host_click", node_id="bold"), tool("host_type", node_id="body", text="x"), DONE],
    )
    result = session.run("make it bold and add x")
    assert result.state is SessionState.COMPLETED and fake.closed
    assert [(item.kind, item.node_id) for item in fake.actions] == [
        (HostActionKind.CLICK, "bold"),
        (HostActionKind.TYPE, "body"),
    ]
    first, second = (request.observations for request in provider.requests[:2])
    assert not first
    output = second[-1]["output"]
    assert output == {"performed": True, "changed": True, "grounding": "accessibility"}
    page = provider.requests[1].current_page
    assert page is not None and page["changed"] is True
    values = {item["node_id"]: item.get("value") for item in page["nodes"]}
    assert values["body"] == "**hello**"


def test_change_flag_follows_the_screen() -> None:
    fake = desktop()
    actuator = HostActuator(fake, POLICY)
    assert [actuator.view()["changed"] for _ in range(2)] == [True, False]
    fake.update_node("body", value="new")
    assert actuator.view()["changed"] is True
    first, second = fake.capture_frame(lambda _: False), fake.capture_frame(lambda _: False)
    assert first.sha256 == second.sha256 and second.changed is False


@pytest.mark.parametrize(
    ("text", "expected"),
    [("scroll down", "down"), ("next tab", "next_tab"), ("close tab", "close_tab")],
)
def test_operator_fast_commands_reach_the_host_without_the_model(text: str, expected: str) -> None:
    fake = desktop()
    session, provider = start(fake, [])
    assert session.run(text).state is SessionState.COMPLETED
    assert [item.key or item.direction for item in fake.actions] == [expected]
    assert provider.requests == []


# --- modes and approval ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("call", "kind"),
    [
        (tool("host_click", node_id="bold"), OverlayKind.CIRCLE),
        (tool("host_click", x=150, y=570), OverlayKind.POINT),
        (tool("host_type", node_id="body", text="x"), OverlayKind.BOX),
        (tool("host_scroll", direction="down"), OverlayKind.ARROW),
        (tool("host_key", key="next_tab"), OverlayKind.CALLOUT),
    ],
)
def test_guide_mode_draws_a_hint_and_changes_nothing(
    call: ModelCompletion, kind: OverlayKind
) -> None:
    fake = desktop()
    before = list(fake.nodes)
    session, _ = start(fake, [call, DONE], AutonomyMode.GUIDE)
    assert session.run("show me").state is SessionState.COMPLETED
    hints = [event for event in session.events if event.type is LiveEventType.OVERLAY_HINT]
    assert [hint.overlay["kind"] for hint in hints if hint.overlay] == [kind.value]
    assert [overlay.kind for overlay in fake.overlays] == [kind]
    assert fake.actions == [] and fake.nodes == before


def test_dry_run_neither_acts_nor_draws() -> None:
    fake = desktop()
    session, _ = start(fake, [tool("host_click", node_id="bold"), DONE], AutonomyMode.DRY_RUN)
    session.run("try")
    assert fake.actions == [] and fake.overlays == []


@pytest.mark.parametrize(
    "call",
    [
        tool("host_click", node_id="send"),
        tool("host_click", x=150, y=320),  # The same Send button, by coordinate.
        tool("host_click", x=150, y=570),  # No node there, so the target is unknown.
        tool("host_key", key="Return"),
        tool("host_key", key="space"),  # No text field has focus: may press a button.
        tool("host_type", node_id="body", text="x\n"),
    ],
)
def test_risky_host_actions_wait_for_approval(call: ModelCompletion) -> None:
    fake = desktop()
    session, _ = start(fake, [call, DONE], AutonomyMode.ASK_RISKY)
    result = session.run("go")
    assert result.state is SessionState.AWAITING_APPROVAL and fake.actions == []
    assert result.approval_id is not None
    session.resolve_approval(result.approval_id, ApprovalDecision.ACCEPT)
    assert len(fake.actions) == 1 and session.state is SessionState.COMPLETED


def test_approval_does_not_carry_over_to_a_changed_target() -> None:
    fake = desktop()
    session, _ = start(fake, [tool("host_click", node_id="send"), DONE], AutonomyMode.ASK_RISKY)
    result = session.run("go")
    fake.update_node("send", label="Send to everyone")
    assert result.approval_id is not None
    session.resolve_approval(result.approval_id, ApprovalDecision.ACCEPT)
    assert fake.actions == []
    assert errors(session)


def test_actions_need_a_matching_permit() -> None:
    fake = desktop()
    actuator = HostActuator(fake, POLICY)
    bold = actuator.describe("host_click", {"node_id": "bold"})
    other = actuator.describe("host_scroll", {"direction": "up"})
    permit = issue_permit(other, POLICY, AutonomyMode.DRIVE, approved=False)
    with pytest.raises(AuthorizationError):
        actuator.perform(bold, permit)
    assert fake.actions == []


def test_host_control_is_off_by_default() -> None:
    fake = desktop()
    session, provider = start(
        fake, [tool("host_click", node_id="bold"), DONE], policy=load_policy()
    )
    session.run("go")
    assert errors(session) == ["host_desktop_not_authorized"]
    assert provider.requests[0].tools == [] and not provider.requests[0].current_page
    assert set(fake.calls) == set()


# --- excluded and private windows ------------------------------------------------------


@pytest.mark.parametrize("front", [window("1Password"), window("Browser", private=True)])
@pytest.mark.parametrize(
    "call",
    [
        tool("host_click", node_id="bold"),
        tool("host_click", x=150, y=120),
        tool("host_key", key="Tab"),
        tool("host_scroll", direction="down"),
        tool("host_focus_app", app="Notes"),
    ],
)
def test_excluded_active_window_blocks_capture_and_actions(
    front: HostWindow, call: ModelCompletion
) -> None:
    fake = desktop(front)
    session, provider = start(fake, [call, DONE])
    session.run("go")
    assert errors(session) == ["excluded_app"]
    assert fake.actions == []
    assert not {"capture_frame", "get_accessibility_tree"} & set(fake.calls)
    page = provider.requests[0].current_page
    assert page is not None and page["withheld"] is True
    assert front.title not in str(page)


def test_background_excluded_windows_are_masked_and_unreachable() -> None:
    fake = desktop()
    actuator = HostActuator(fake, POLICY)
    frame = actuator.capture()
    assert frame.masked_window_ids == {"w-Bitwarden"}
    assert b"Vault row" not in frame.image
    assert "Vault row" not in str(actuator.view())
    with pytest.raises(ToolError):
        actuator.describe("host_click", {"node_id": "vault"})
    with pytest.raises(AuthorizationError, match="excluded"):
        actuator.describe("host_click", {"x": 950, "y": 120})
    focus = actuator.describe("host_focus_app", {"app": "Bitwarden"})
    assert decide(focus, POLICY, AutonomyMode.DRIVE).code == "excluded_app"


def test_a_driver_that_forgets_to_mask_is_refused() -> None:
    fake = desktop(leaks_excluded_windows=True)
    actuator = HostActuator(fake, POLICY)
    with pytest.raises(AuthorizationError):
        actuator.capture()
    assert actuator.view()["withheld"] is True


def test_a_window_on_top_of_the_target_stops_the_click() -> None:
    fake = desktop()
    fake.windows.insert(1, fake.windows[0])
    fake.windows[0] = window("Popup", bounds=(90, 90, 300, 100))
    with pytest.raises(ToolError, match="covered"):
        HostActuator(fake, POLICY).describe("host_click", {"node_id": "bold"})


@pytest.mark.parametrize("arguments", [{"node_id": "bold"}, {"x": 200, "y": 120}])
@pytest.mark.parametrize("changes", [{"label": "Archive"}, {"bounds": (100, 90, 200, 40)}])
def test_a_target_that_changed_while_the_model_was_thinking_is_not_clicked(
    arguments: dict[str, Any], changes: dict[str, Any]
) -> None:
    fake = desktop()

    def change(turn: int) -> None:
        if turn == 1:
            fake.update_node("bold", **changes)

    script = [tool("host_click", **arguments), tool("host_click", **arguments), DONE]
    session, _ = start(fake, script, hook=change)
    session.run("make it bold")
    assert "stale_element" in errors(session)
    # The model then saw the new screen, so the same click is a fresh decision.
    assert len(fake.actions) == 1


@pytest.mark.parametrize("arguments", [{"node_id": "new"}, {"x": 200, "y": 520}])
def test_a_target_that_was_not_there_when_viewed_is_not_clicked(arguments: dict[str, Any]) -> None:
    fake = desktop()
    actuator = HostActuator(fake, POLICY)
    actuator.view()
    fake.nodes.append(node("new", "button", "Install", 500))
    with pytest.raises(ToolError) as caught:
        actuator.describe("host_click", arguments)
    assert caught.value.code == "stale_element"


def test_a_window_that_opened_since_the_view_stops_a_coordinate_click() -> None:
    fake = desktop()
    actuator = HostActuator(fake, POLICY)
    actuator.view()
    fake.windows.insert(0, window("Popup", bounds=(500, 100, 200, 200)))
    with pytest.raises(ToolError) as caught:
        actuator.describe("host_click", {"x": 600, "y": 150})
    assert caught.value.code == "stale_element"


def test_a_change_elsewhere_does_not_stop_the_click() -> None:
    fake = desktop()
    actuator = HostActuator(fake, POLICY)
    actuator.view()
    fake.update_node("send", label="Send now")
    fake.update_node("bold", value="on")
    assert actuator.describe("host_click", {"node_id": "bold"}).target is not None


def test_action_that_opens_an_excluded_app_does_not_leak_the_new_screen() -> None:
    fake = desktop()
    fake.on_click["bold"] = lambda host: host.activate("Bitwarden")
    session, provider = start(fake, [tool("host_click", node_id="bold"), DONE])
    session.run("go")
    assert provider.requests[1].observations[-1]["output"]["changed"] is None
    page = provider.requests[1].current_page
    assert page is not None and page["withheld"] is True


def test_credentials_are_redacted_and_never_typed() -> None:
    fake = desktop()
    sink = MemorySink()
    session, provider = start(
        fake, [tool("host_type", node_id="pw", text="hunter2-typed"), DONE], trace_sink=sink
    )
    result = session.run("log me in")
    action = HostActuator(desktop(), POLICY).describe("host_type", {"node_id": "pw", "text": "x"})
    assert action.risk is RiskLevel.CREDENTIAL
    assert fake.actions == [] and result.state is not SessionState.AWAITING_APPROVAL
    page = provider.requests[0].current_page
    assert page is not None
    assert {item["node_id"]: item.get("value") for item in page["nodes"]}["pw"] == REDACTED
    seen = str(provider.requests) + str(session.events) + str(sink.events)
    assert SECRET not in seen and "hunter2-typed" not in seen


# --- where a typed value comes from ----------------------------------------------------


@pytest.mark.parametrize(
    ("objective", "shown", "text", "sourced"),
    [
        ("write Ana Ruiz", "", "ana ruíz", True),
        ("copy the amount", "Amount due: 218.40 EUR, by 9 June", "218.40", True),
        ("copy the amount", "Amount due: 218.40 EUR", "40", False),
        ("copy the change", "Change 5", "-5", False),
        ("copy the change", "Change -5", "-5", True),
        ("copy the code", "Code K-7052.", "K-7052", True),
        ("write the colour", "The car was covered", "red", False),
        ("write the colour", "", "***", False),
        ("clear the field", "", " ", True),
        ("write the name", "Lena Fors", "Fors Lena", False),
    ],
)
def test_a_typed_value_needs_a_source(objective: str, shown: str, text: str, sourced: bool) -> None:
    fake = desktop()
    fake.update_node("send", value=shown)
    session, _ = start(fake, [tool("host_type", node_id="body", text=text), DONE])
    session.run(objective)
    # In drive there is nobody to ask, so a value without a source is refused.
    assert [item.text for item in fake.actions] == ([text] if sourced else [])
    assert errors(session) == ([] if sourced else ["unsourced_value"])


def test_a_general_permission_does_not_cover_a_made_up_value() -> None:
    fake = desktop()
    policy = POLICY.model_copy(
        update={"allow_external_side_effects": True, "allow_credential_access": True}
    )
    calls = [tool("host_type", node_id=field, text="made up") for field in ("body", "pw")]
    session, _ = start(fake, [*calls, DONE], policy=policy)
    session.run("fill in the form")
    assert fake.actions == [] and errors(session) == ["unsourced_value"] * 2


def test_the_operator_approves_one_made_up_value_and_it_is_no_source_later() -> None:
    fake = desktop()
    fake.nodes.append(node("name", "textbox", "Name", 500, value=""))
    script = [tool("host_type", node_id=field, text="red") for field in ("body", "name")]
    session, _ = start(fake, [*script, DONE], AutonomyMode.ASK_RISKY)
    asked = session.run("write the colour of the car")
    assert asked.state is SessionState.AWAITING_APPROVAL and fake.actions == []
    question = session.events[-1]
    assert question.reason == UNSOURCED and question.arguments["text"] == "red"  # type: ignore[index]
    again = session.resolve_approval(asked.approval_id or "", ApprovalDecision.ACCEPT)
    # "red" is on the screen now, but only because the model typed it.
    assert again.state is SessionState.AWAITING_APPROVAL
    assert [item.node_id for item in fake.actions] == ["body"]
    session.resolve_approval(again.approval_id or "", ApprovalDecision.DECLINE)
    assert [item.node_id for item in fake.actions] == ["body"]


def test_other_guesses_for_a_declined_field_are_not_asked_forever() -> None:
    fake = desktop()
    colours = ("red", "blue", "green", "black")
    script = [tool("host_type", node_id="body", text=text) for text in colours]
    session, _ = start(fake, [*script, DONE], AutonomyMode.ASK_RISKY)
    result = session.run("write the colour of the car")
    questions = 0
    while result.state is SessionState.AWAITING_APPROVAL:
        questions += 1
        result = session.resolve_approval(result.approval_id or "", ApprovalDecision.DECLINE)
    assert questions == 2 and fake.actions == []


def test_a_value_may_come_from_an_earlier_view_or_from_the_operator() -> None:
    fake = desktop()
    fake.update_node("send", value="Ticket K-7052")
    fake.on_click["bold"] = lambda host: host.update_node("send", value="")
    script = [tool("host_click", node_id="bold"), tool("host_type", node_id="body", text="K-7052")]
    session, _ = start(fake, [*script, DONE])
    session.run("write the ticket number")
    assert [item.text for item in fake.actions][1:] == ["K-7052"]

    fake = desktop()
    session, _ = start(
        fake,
        [tool("host_click", node_id="bold"), tool("host_type", node_id="body", text="blue"), DONE],
        hook=lambda turn: session.steer("use blue") if turn == 1 else None,
    )
    session.run("write the colour")
    assert [item.text for item in fake.actions][1:] == ["blue"]


@pytest.mark.parametrize(
    ("answer", "label", "unsourced"),
    [
        ("218.40", "answer_produced", ()),
        ("The total is 219.40, due on 9 June", "answer_produced", ("219.40",)),
        ("Ana Ruiz", "answer_produced", ()),
        ("red", "answer_produced", ("red",)),
        ("no", "answer_produced", ()),
        ("Only 7 were copied", "execution_blocked", ("7",)),
        ("300", "answer_produced", ("300",)),  # Only the position of a control, never its text.
        ("The page shows the letter", "answer_produced", ()),
        ("The screen is only 800 wide", "execution_blocked", ()),
    ],
)
def test_a_made_up_value_in_the_answer_is_named(
    answer: str, label: str, unsourced: tuple[str, ...]
) -> None:
    fake = desktop()
    fake.update_node("send", value="Ana Ruiz owes 218.40 by 9 June")
    done = DONE.model_copy(update={"answer": answer, "disposition": label})
    session, _ = start(fake, [tool("host_observe"), done])
    result = session.run("read the letter")
    assert result.unsourced == unsourced and result.answer == answer
    assert (session.events[-1].reason or "").startswith("no source for") is bool(unsourced)


# --- user takeover ---------------------------------------------------------------------


def test_takeover_while_the_model_thinks_yields_before_acting() -> None:
    fake = desktop()

    def grab(turn: int) -> None:
        if turn == 1:
            fake.user_moves_mouse()

    session, _ = start(
        fake,
        [tool("host_click", node_id="bold"), tool("host_click", node_id="bold"), DONE],
        hook=grab,
    )
    result = session.run("go")
    assert (result.state, result.hold_reason) == (SessionState.PAUSED, "user_takeover")
    assert fake.actions == []
    assert session.resume().state is SessionState.PAUSED  # Still in the user's hands.
    fake.user_stops()
    assert session.resume().state is SessionState.COMPLETED
    assert len(fake.actions) == 1


def test_takeover_in_the_last_moment_is_caught_by_the_actuator() -> None:
    fake = desktop()
    actuator = HostActuator(fake, POLICY)
    action = actuator.describe("host_click", {"node_id": "bold"})
    permit = issue_permit(action, POLICY, AutonomyMode.DRIVE, approved=False)
    fake.user_moves_mouse()
    with pytest.raises(ToolError) as caught:
        actuator.perform(action, permit)
    assert caught.value.code == "user_takeover" and fake.actions == []


# --- inputs and native stubs -----------------------------------------------------------


@pytest.mark.parametrize(
    ("tool_id", "arguments"),
    [
        ("host_click", {}),
        ("host_click", {"x": 1}),
        ("host_click", {"node_id": "bold", "x": 1, "y": 1}),
        ("host_key", {"key": "ctrl+alt+Delete"}),
        ("host_type", {"node_id": "body", "text": "a\x1b[2J"}),
        ("host_type", {"node_id": "bold", "text": "not a field"}),
        ("host_wait", {"seconds": 3600}),
        ("host_scroll", {"direction": "sideways"}),
    ],
)
def test_malformed_host_calls_are_refused(tool_id: str, arguments: dict[str, Any]) -> None:
    with pytest.raises(ToolError):
        HostActuator(desktop(), POLICY).describe(tool_id, arguments)


@pytest.mark.parametrize(
    ("platform", "name"),
    [("darwin", "macOS"), ("win32", "Windows"), ("linux", "Linux"), ("plan9", "plan9")],
)
def test_native_drivers_are_explicit_stubs(platform: str, name: str) -> None:
    with pytest.raises(NotImplementedError, match=name) as caught:
        native_host_driver(platform)
    assert "FakeHostDriver" in str(caught.value)


@pytest.mark.parametrize("key", ["ctrl+c", "ctrl+v", "ctrl+x", "copy", "paste"])
def test_the_clipboard_is_out_of_reach(key: str) -> None:
    """No tool offers it, and the shortcuts that would use it are refused."""

    fake = desktop()
    session, _ = start(fake, [tool("host_key", key=key), DONE])
    assert "clipboard" not in repr(HostActuator(fake, POLICY).tools()).lower()
    session.run("Copy the note")
    assert errors(session) == ["invalid_tool_arguments"] and not fake.actions


def test_a_success_claim_after_an_action_without_effect_is_challenged_once() -> None:
    dead = tool("host_click", node_id="body")  # Clicking the text field changes nothing.
    session, provider = start(desktop(), [dead, DONE, DONE])
    assert session.run("go").state is SessionState.COMPLETED  # A repeat claim ends it.
    assert len(provider.requests) == 3
    assert provider.requests[2].last_error_class == "no_observed_effect"

    session, provider = start(desktop(), [tool("host_click", node_id="bold"), DONE])
    session.run("go")
    assert len(provider.requests) == 2  # A visible change needs no second look.

    session, provider = start(desktop(), [tool("host_click", node_id="send"), DONE])
    session.run("go")
    assert len(provider.requests) == 2  # Never nudge a model to send twice.
