"""Trusted runtime capability manifest. Model classification is not a security boundary."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from virtual_insanity.core.contracts import ExecutionMode, MissionRequest
from virtual_insanity.core.errors import UnsupportedExecutionError
from virtual_insanity.execution.policy import ExecutionPolicy


class CapabilityState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    available: bool
    enabled: bool
    authorized: bool

    def ready(self) -> bool:
        return self.available and self.enabled and self.authorized


class CapabilityManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    programmatic: CapabilityState
    browser: CapabilityState
    visual: CapabilityState
    research: CapabilityState
    isolation_configured: bool = False
    isolation_blocked_reason: str | None = None

    def enabled_modalities(self) -> set[ExecutionMode]:
        modes = {ExecutionMode.PROGRAMMATIC}
        if self.browser.ready():
            modes.add(ExecutionMode.BROWSER)
        return modes


def inspect_browser_runtime() -> dict[str, bool | str | None]:
    installed = False
    chromium = False
    isolation = False
    operational = False
    reason: str | None = None
    try:
        import playwright  # noqa: F401

        installed = True
    except Exception as exc:
        reason = f"playwright import failed: {type(exc).__name__}"
        return {
            "installed": False,
            "chromium": False,
            "isolation": False,
            "operational": False,
            "reason": reason,
        }
    try:
        from virtual_insanity.browser.runtime import probe_browser

        probe = probe_browser()
        chromium = bool(probe.get("chromium"))
        isolation = bool(probe.get("isolation"))
        operational = bool(probe.get("operational"))
        reason = None if operational else str(probe.get("reason") or "browser probe failed")
    except Exception as exc:
        reason = f"browser probe failed: {type(exc).__name__}"
    return {
        "installed": installed,
        "chromium": chromium,
        "isolation": isolation,
        "operational": operational,
        "reason": reason,
    }


def build_manifest(
    request: MissionRequest,
    policy: ExecutionPolicy,
    *,
    browser_probe: dict[str, bool | str | None] | None = None,
) -> CapabilityManifest:
    browser_requested = request.browser_requested()
    research_requested = request.research_requested()
    visual_requested = request.execution_mode is ExecutionMode.VISUAL or (
        "visual" in request.required_capabilities
    )
    probe = browser_probe if browser_probe is not None else inspect_browser_runtime()
    isolation = bool(probe.get("isolation") or probe.get("fixture_isolation"))
    browser_available = bool(
        probe.get("installed") and probe.get("chromium") and isolation and probe.get("operational")
    )
    blocked_reason = None if isolation else str(probe.get("reason") or "isolation not configured")
    if visual_requested:
        blocked_reason = "visual modality is not implemented"
    return CapabilityManifest(
        programmatic=CapabilityState(available=True, enabled=True, authorized=True),
        browser=CapabilityState(
            available=browser_available,
            enabled=browser_requested,
            authorized=ExecutionMode.BROWSER in policy.supported_modalities,
        ),
        visual=CapabilityState(
            available=False,
            enabled=visual_requested,
            authorized=False,
        ),
        research=CapabilityState(
            available=True,
            enabled=research_requested,
            authorized=policy.allow_research,
        ),
        isolation_configured=isolation,
        isolation_blocked_reason=blocked_reason,
    )


def enforce_requested_capabilities(manifest: CapabilityManifest) -> None:
    if manifest.visual.enabled:
        raise UnsupportedExecutionError(
            "visual execution is not implemented",
            code="capability_unavailable",
        )
    if manifest.browser.enabled and not manifest.isolation_configured:
        raise UnsupportedExecutionError(
            manifest.isolation_blocked_reason or "browser isolation is not configured",
            code="browser_isolation_blocked",
        )
    if manifest.browser.enabled and not manifest.browser.authorized:
        raise UnsupportedExecutionError(
            "browser execution is not authorized by policy",
            code="browser_not_authorized",
        )
    if manifest.browser.enabled and not manifest.browser.available:
        raise UnsupportedExecutionError(
            manifest.isolation_blocked_reason or "browser runtime is not available",
            code="capability_unavailable",
        )
    if manifest.research.enabled and not manifest.research.authorized:
        raise UnsupportedExecutionError(
            "research is not authorized by policy",
            code="research_not_authorized",
        )
