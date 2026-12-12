from __future__ import annotations

from pathlib import Path

import pytest

from virtual_insanity.core.contracts import ActionRequest, ExecutionMode, PermissionClass
from virtual_insanity.core.errors import (
    AuthorizationError,
    ConfigurationError,
    UnsupportedExecutionError,
)
from virtual_insanity.execution.base import FailClosedAdapter
from virtual_insanity.execution.policy import authorize_action, load_policy, require_dry_run


def test_unsupported_modality_rejected() -> None:
    action = ActionRequest(
        action_id="a1",
        modality=ExecutionMode.VISUAL,
        tool_id="desktop.click",
        arguments={},
    )
    with pytest.raises(UnsupportedExecutionError):
        authorize_action(action)


def test_unknown_tool_rejected_when_modality_listed() -> None:
    policy = load_policy()
    policy = policy.model_copy(update={"supported_modalities": [ExecutionMode.PROGRAMMATIC]})
    action = ActionRequest(
        action_id="a2",
        modality=ExecutionMode.PROGRAMMATIC,
        tool_id="shell",
    )
    with pytest.raises(AuthorizationError, match="not authorized"):
        authorize_action(action, policy)


def test_external_side_effects_blocked() -> None:
    policy = load_policy().model_copy(
        update={
            "supported_modalities": [ExecutionMode.PROGRAMMATIC],
            "supported_tools": ["calculator"],
        }
    )
    action = ActionRequest(
        action_id="a3",
        modality=ExecutionMode.PROGRAMMATIC,
        tool_id="calculator",
        permission=PermissionClass.EXTERNAL_SIDE_EFFECT,
    )
    with pytest.raises(AuthorizationError, match="escalation"):
        authorize_action(action, policy)


def test_live_execution_blocked() -> None:
    policy = load_policy().model_copy(update={"allow_non_dry_run": False})
    with pytest.raises(UnsupportedExecutionError, match="live execution"):
        require_dry_run(False, policy)


def test_adapter_never_executes() -> None:
    adapter = FailClosedAdapter(ExecutionMode.VISUAL)
    action = ActionRequest(action_id="a4", modality=ExecutionMode.VISUAL, tool_id="mouse.move")
    with pytest.raises(UnsupportedExecutionError):
        adapter.execute(action)


def test_invalid_policy_file(tmp_path: Path) -> None:
    path = tmp_path / "policy.yaml"
    path.write_text("[]\n", encoding="utf-8")
    with pytest.raises(ConfigurationError):
        load_policy(path)
