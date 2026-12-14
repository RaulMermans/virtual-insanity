from __future__ import annotations

from virtual_insanity.core.contracts import ActionRequest, ExecutionMode, PermissionClass
from virtual_insanity.core.errors import AuthorizationError, ToolError
from virtual_insanity.desktop.session import DesktopSession
from virtual_insanity.desktop.worker import docker_run_args, isolation_violations, type_argv
from virtual_insanity.execution.policy import authorize_action, load_policy


def test_worker_args_drop_host_surfaces() -> None:
    args = docker_run_args(name="vi-desk-test1", apps=("fixture",), mission="click", layout_seed=1)
    assert isolation_violations(args) == []
    joined = " ".join(args)
    assert "--network" in args and "none" in args
    assert "--privileged" not in args
    assert "-v" not in args
    assert "--volume" not in args
    assert "/var/run/docker.sock" not in joined
    assert "/tmp/.X11-unix" not in joined
    assert "/dev/input" not in joined
    assert "no-new-privileges:true" in joined


def test_type_argv_does_not_invoke_a_shell() -> None:
    argv = type_argv("hello world")
    assert argv[0] == "xdotool"
    assert argv[-1] == "hello world"
    assert "sh" not in argv
    assert "-c" not in argv


def test_type_rejects_command_metacharacters() -> None:
    for payload in ("hello; rm", "`id`", "$(id)", "a&&b"):
        try:
            type_argv(payload)
            raise AssertionError(payload)
        except ValueError:
            pass


def test_stale_observation_is_rejected() -> None:
    session = DesktopSession()
    session.current_observation_id = "obs-0001"
    session.observations["obs-0001"] = {
        "width": 1024,
        "height": 768,
        "bytes": b"",
        "generation": 1,
    }
    session.current_observation_id = "obs-0002"
    session.observations["obs-0002"] = {
        "width": 1024,
        "height": 768,
        "bytes": b"",
        "generation": 2,
    }
    try:
        session.click(x=10, y=10, observation_id="obs-0001")
        raise AssertionError("stale click must fail")
    except ToolError as exc:
        assert exc.code == "stale_element"


def test_desktop_click_requires_visual_enabled() -> None:
    policy = load_policy()
    action = ActionRequest(
        action_id="d1",
        modality=ExecutionMode.VISUAL,
        tool_id="desktop_click",
        arguments={"x": 10, "y": 10, "observation_id": "obs-0001"},
        permission=PermissionClass.DESKTOP_INTERACTION,
    )
    try:
        authorize_action(action, policy)
        raise AssertionError("visual must be mission-enabled")
    except Exception as exc:
        assert type(exc).__name__ in {"UnsupportedExecutionError", "AuthorizationError"}


def test_desktop_click_authorized_when_enabled() -> None:
    policy = load_policy()
    action = ActionRequest(
        action_id="d2",
        modality=ExecutionMode.VISUAL,
        tool_id="desktop_click",
        arguments={"x": 10, "y": 10, "observation_id": "obs-0001"},
        permission=PermissionClass.DESKTOP_INTERACTION,
    )
    authorize_action(
        action,
        policy,
        enabled_modalities={ExecutionMode.VISUAL},
        desktop_interaction_enabled=True,
    )


def test_observe_is_not_universal_write() -> None:
    policy = load_policy()
    action = ActionRequest(
        action_id="d3",
        modality=ExecutionMode.VISUAL,
        tool_id="desktop_observe",
        arguments={},
        permission=PermissionClass.READ_ONLY,
    )
    authorize_action(action, policy, enabled_modalities={ExecutionMode.VISUAL})


def test_permission_label_cannot_escalate_observe_to_click() -> None:
    policy = load_policy()
    action = ActionRequest(
        action_id="d4",
        modality=ExecutionMode.VISUAL,
        tool_id="desktop_observe",
        arguments={},
        permission=PermissionClass.DESKTOP_INTERACTION,
    )
    try:
        authorize_action(
            action,
            policy,
            enabled_modalities={ExecutionMode.VISUAL},
            desktop_interaction_enabled=True,
        )
        raise AssertionError("observe cannot be labeled desktop_interaction")
    except AuthorizationError:
        pass
