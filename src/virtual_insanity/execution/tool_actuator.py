"""Live actuators over the tool registry, the browser session, and the host desktop."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from virtual_insanity.browser.session import FIXTURE_HOST, BrowserSession
from virtual_insanity.browser.tools import resolve_browser_target
from virtual_insanity.core.contracts import ActionRequest, ExecutionMode
from virtual_insanity.core.errors import AuthorizationError
from virtual_insanity.execution.autonomy import (
    ActionDescriptor,
    ActionPermit,
    ActionTarget,
    AutonomyMode,
    classify_action,
    exclusion_reason,
    registry_action_kind,
)
from virtual_insanity.execution.base import LiveActuator, require_permit
from virtual_insanity.execution.policy import ExecutionPolicy, authorize_action
from virtual_insanity.tools.io import ToolContext
from virtual_insanity.tools.registry import execute_tool, get_registry, select_tools
from virtual_insanity.workspace import Workspace, close_workspace

_SITE_ORIGIN = f"http://{FIXTURE_HOST}"


class ToolActuator:
    """Registered programmatic and browser tools. Owns the browser and workspace it is given."""

    def __init__(
        self,
        *,
        policy: ExecutionPolicy,
        workspace: Workspace | None = None,
        browser: BrowserSession | None = None,
        write_allowed: bool = False,
        tool_timeout_seconds: float = 30.0,
    ) -> None:
        # The session applies autonomy itself; here only the base policy must still hold.
        self._base_policy = policy.model_copy(update={"autonomy_mode": AutonomyMode.DRIVE})
        self._terms = tuple(policy.sensitive_field_patterns)
        self._browser = browser
        self._workspace = workspace
        self._write_allowed = write_allowed
        self._timeout = tool_timeout_seconds
        self._context = ToolContext(workspace, write_allowed=write_allowed, browser=browser)
        self._acted = False
        self._modalities = {ExecutionMode.PROGRAMMATIC}
        if browser is not None:
            self._modalities.add(ExecutionMode.BROWSER)

    def tools(self) -> list[dict[str, Any]]:
        policy = self._base_policy
        files = {} if self._workspace is None else self._workspace.files
        suffixes = {Path(item.name).suffix.lower() for item in files.values()}
        specs = select_tools(
            supported_tools=list(policy.supported_tools),
            modality=None,
            workspace_present=self._workspace is not None,
            write_allowed=self._write_allowed,
            allow_workspace_write=policy.allow_workspace_write,
            enabled_modalities=self._modalities,
            # As in the agent: no reader for a file type the workspace does not hold.
            workspace_suffixes=suffixes,
        )
        return [spec.model_tool_card(protocol="json_v2") for spec in specs.values()]

    def origins(self) -> frozenset[str]:
        if self._browser is None:
            return frozenset()
        # The served port is random, so an operator names the site by its fixed host instead.
        return frozenset({_SITE_ORIGIN, *filter(None, [self._browser.origin])})

    def view(self) -> dict[str, Any] | None:
        """The start page until a browser tool runs; afterwards observations carry the page."""

        if self._acted or self._browser is None:
            return None
        host = urlsplit(self._browser.origin or "").hostname
        if exclusion_reason(ActionTarget(domain=host), self._base_policy) is not None:
            return {"withheld": True, "reason": "domain is excluded by policy", "untrusted": True}
        return self._browser.initial_snapshot

    def describe(self, tool_id: str, arguments: dict[str, Any]) -> ActionDescriptor:
        spec = get_registry().get(tool_id)
        if spec is None:
            raise AuthorizationError("tool is not registered", code="unknown_tool")
        authorize_action(
            ActionRequest(
                action_id=uuid.uuid4().hex,
                modality=spec.modality,
                tool_id=tool_id,
                arguments=arguments,
                permission=spec.permission,
            ),
            self._base_policy,
            workspace_write=self._write_allowed,
            enabled_modalities=self._modalities,
        )
        target: ActionTarget | None = None
        if spec.modality is ExecutionMode.BROWSER and self._browser is not None:
            target = resolve_browser_target(self._browser, tool_id, arguments)
        kind = registry_action_kind(tool_id, spec.permission.value)
        return classify_action(tool_id, arguments, kind, target, sensitive_terms=self._terms)

    def perform(self, action: ActionDescriptor, permit: ActionPermit) -> dict[str, Any]:
        require_permit(action, permit)
        spec = get_registry()[action.tool_id]
        self._acted = self._acted or spec.modality is ExecutionMode.BROWSER
        return execute_tool(
            spec,
            action.arguments,
            timeout_seconds=self._timeout,
            context=self._context,
        )

    def show_hint(self, action: ActionDescriptor) -> dict[str, Any]:
        label = "" if action.target is None else action.target.label
        return {"kind": "callout", "text": f"{action.tool_id} {label}".strip()[:200]}

    def user_took_over(self) -> bool:
        return False

    def fast_action(self, name: str, argument: str | None) -> tuple[str, dict[str, Any]] | None:
        # The browser session has one tab and no scroll tool, so only same-origin URLs apply.
        if name != "open_url" or argument is None:
            return None
        parsed = urlsplit(argument)
        if f"{parsed.scheme}://{parsed.netloc}" not in self.origins():
            return None
        return "browser_navigate", {"path": parsed.path or "/"}

    def close(self) -> None:
        try:
            if self._browser is not None:
                self._browser.close()
        finally:
            if self._workspace is not None:
                close_workspace(self._workspace)


class CombinedActuator:
    """Registered tools and the host desktop in one session. ``host_*`` tools go to the host.

    Each side keeps its own policy checks; this class only routes.
    """

    def __init__(self, tools: LiveActuator, host: LiveActuator) -> None:
        self._tools = tools
        self._host = host
        # The model sees the surface it used last. Until then, the tools' start page, if any.
        self._current: LiveActuator | None = None

    def _side(self, tool_id: str) -> LiveActuator:
        return self._host if tool_id.startswith("host_") else self._tools

    def tools(self) -> list[dict[str, Any]]:
        return [*self._tools.tools(), *self._host.tools()]

    def origins(self) -> frozenset[str]:
        return self._tools.origins() | self._host.origins()

    def view(self) -> dict[str, Any] | None:
        if self._current is not None:
            return self._current.view()
        return self._tools.view() or self._host.view()

    def describe(self, tool_id: str, arguments: dict[str, Any]) -> ActionDescriptor:
        return self._side(tool_id).describe(tool_id, arguments)

    def perform(self, action: ActionDescriptor, permit: ActionPermit) -> dict[str, Any]:
        output = self._side(action.tool_id).perform(action, permit)
        if action.tool_id.startswith(("host_", "browser_")):
            self._current = self._side(action.tool_id)
        return output

    def show_hint(self, action: ActionDescriptor) -> dict[str, Any]:
        return self._side(action.tool_id).show_hint(action)

    def user_took_over(self) -> bool:
        return self._tools.user_took_over() or self._host.user_took_over()

    def fast_action(self, name: str, argument: str | None) -> tuple[str, dict[str, Any]] | None:
        return self._tools.fast_action(name, argument) or self._host.fast_action(name, argument)

    def close(self) -> None:
        try:
            self._tools.close()
        finally:
            self._host.close()
