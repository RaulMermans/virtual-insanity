from __future__ import annotations

import pytest
from typer.testing import CliRunner

from virtual_insanity.cli import app
from virtual_insanity.core.contracts import ActionRequest, ExecutionMode, PermissionClass
from virtual_insanity.core.errors import AuthorizationError, UnsupportedExecutionError
from virtual_insanity.execution.policy import authorize_action

runner = CliRunner()


def test_cli_blocks_live_execution() -> None:
    result = runner.invoke(app, ["run", "delete production data"])
    assert result.exit_code != 0
    combined = (result.stdout + result.stderr).lower()
    assert (
        "blocked" in combined
        or "dry-run" in combined
        or "not implemented" in combined
        or "provider" in combined
    )


def test_visual_modality_not_executable() -> None:
    action = ActionRequest(
        action_id="vis-1",
        modality=ExecutionMode.VISUAL,
        tool_id="desktop.click",
        permission=PermissionClass.WRITE,
    )
    with pytest.raises((UnsupportedExecutionError, AuthorizationError)):
        authorize_action(action)


def test_programmatic_code_action_blocked() -> None:
    action = ActionRequest(
        action_id="code-1",
        modality=ExecutionMode.PROGRAMMATIC,
        tool_id="python.exec",
        arguments={"source": "import os; os.system('true')"},
        permission=PermissionClass.EXTERNAL_SIDE_EFFECT,
    )
    with pytest.raises((UnsupportedExecutionError, AuthorizationError)):
        authorize_action(action)
