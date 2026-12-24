"""Execution adapter boundary. Browser/visual adapters remain fail-closed."""

from __future__ import annotations

from typing import Any, Protocol

from virtual_insanity.core.contracts import ActionRequest, ActionResult, ExecutionMode
from virtual_insanity.core.errors import AuthorizationError, UnsupportedExecutionError
from virtual_insanity.execution.autonomy import ActionDescriptor, ActionPermit
from virtual_insanity.execution.policy import authorize_action


class ExecutionAdapter(Protocol):
    modality: ExecutionMode

    def execute(self, action: ActionRequest) -> ActionResult: ...


class LiveActuator(Protocol):
    """What an interactive session acts through. The session decides; the actuator enforces."""

    def tools(self) -> list[dict[str, Any]]:
        """Tool cards the base policy allows. The only tools shown to a model."""
        ...

    def describe(self, tool_id: str, arguments: dict[str, Any]) -> ActionDescriptor:
        """Validate against the base policy and classify against the current target."""
        ...

    def perform(self, action: ActionDescriptor, permit: ActionPermit) -> dict[str, Any]:
        """Run one action. Must call ``require_permit`` first."""
        ...

    def show_hint(self, action: ActionDescriptor) -> dict[str, Any]:
        """Annotate the proposed action without performing it; returns the overlay."""
        ...

    def user_took_over(self) -> bool: ...

    def origins(self) -> frozenset[str]:
        """Origins a fast ``open`` command may use beyond public https."""
        ...

    def view(self) -> dict[str, Any] | None:
        """Current screen for the next model call, or None to use the observations."""
        ...

    def fast_action(self, name: str, argument: str | None) -> tuple[str, dict[str, Any]] | None:
        """Translate a parsed operator command, or None when it does not apply here."""
        ...

    def close(self) -> None: ...


def require_permit(action: ActionDescriptor, permit: ActionPermit) -> None:
    if not isinstance(permit, ActionPermit) or permit.digest != action.digest:
        raise AuthorizationError("action has no matching permit", code="approval_invalid")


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
