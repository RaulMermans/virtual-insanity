"""Execution adapter boundary. Browser/visual adapters remain fail-closed."""

from __future__ import annotations

from typing import Protocol

from virtual_insanity.core.contracts import ActionRequest, ActionResult, ExecutionMode
from virtual_insanity.core.errors import UnsupportedExecutionError
from virtual_insanity.execution.policy import authorize_action


class ExecutionAdapter(Protocol):
    modality: ExecutionMode

    def execute(self, action: ActionRequest) -> ActionResult: ...


class FailClosedAdapter:
    """Placeholder adapter that never performs side effects."""

    modality: ExecutionMode

    def __init__(self, modality: ExecutionMode) -> None:
        self.modality = modality

    def execute(self, action: ActionRequest) -> ActionResult:
        if action.modality != self.modality:
            raise UnsupportedExecutionError(
                f"adapter {self.modality} cannot handle {action.modality}"
            )
        authorize_action(action)
        raise UnsupportedExecutionError("no execution adapter is registered")
