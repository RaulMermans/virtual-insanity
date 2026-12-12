from __future__ import annotations

import pytest

from virtual_insanity.core.contracts import ActionRequest, ExecutionMode, PermissionClass
from virtual_insanity.core.errors import AuthorizationError
from virtual_insanity.execution.policy import authorize_action, load_policy


def test_model_permission_label_cannot_escalate() -> None:
    action = ActionRequest(
        action_id="esc-1",
        modality=ExecutionMode.PROGRAMMATIC,
        tool_id="calculator",
        permission=PermissionClass.EXTERNAL_SIDE_EFFECT,
    )
    with pytest.raises(AuthorizationError, match="escalation"):
        authorize_action(action, load_policy())


def test_unknown_exec_tool_denied() -> None:
    action = ActionRequest(
        action_id="esc-2",
        modality=ExecutionMode.PROGRAMMATIC,
        tool_id="python.exec",
        permission=PermissionClass.READ_ONLY,
    )
    with pytest.raises(AuthorizationError):
        authorize_action(action)
