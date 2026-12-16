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
    visual_only: bool = False
    image_understanding: bool = False
    desktop_dependencies: bool = False
    graphical_session: bool = False
    visual_observation: bool = False
    visual_interaction: bool = False

    def enabled_modalities(self) -> set[ExecutionMode]:
        if self.visual_only and self.visual.ready():
            return {ExecutionMode.VISUAL}
        modes: set[ExecutionMode] = set()
        if self.programmatic.ready():
            modes.add(ExecutionMode.PROGRAMMATIC)
        if self.browser.ready():
            modes.add(ExecutionMode.BROWSER)
        if self.visual.ready():
            modes.add(ExecutionMode.VISUAL)
        return modes


def inspect_browser_runtime(*, launch_probe: bool = True) -> dict[str, bool | str | None]:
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

        probe = probe_browser(launch=launch_probe)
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


def inspect_desktop_runtime(
    *, live_probe: bool = False, skip_live_probe: bool = False
) -> dict[str, bool | str | None | int]:
    try:
        from virtual_insanity.desktop.session import inspect_desktop_runtime as probe_desktop
        from virtual_insanity.tools.vision import vision_status

        desktop = probe_desktop(live_probe=live_probe, skip_live_probe=skip_live_probe)
        vision = vision_status()
        desktop["image_understanding"] = bool(vision.get("ready"))
        desktop["vision_reason"] = None if vision.get("ready") else str(vision.get("reason"))
        return desktop
    except Exception as exc:
        return {
            "docker": False,
            "image": False,
            "isolation": False,
            "operational": False,
            "image_understanding": False,
            "reason": f"desktop probe failed: {type(exc).__name__}",
        }


def build_manifest(
    request: MissionRequest,
    policy: ExecutionPolicy,
    *,
    browser_probe: dict[str, bool | str | None] | None = None,
    desktop_probe: dict[str, bool | str | None | int] | None = None,
) -> CapabilityManifest:
    browser_requested = request.browser_requested()
    research_requested = request.research_requested()
    visual_requested = request.visual_requested()
    allowed = set(request.allowed_modalities or list(ExecutionMode))
    optional_browser = (
        request.adaptive_routing
        and "browser" not in request.required_capabilities
        and request.execution_mode is not ExecutionMode.BROWSER
    )
    optional_visual = (
        request.adaptive_routing
        and "visual" not in request.required_capabilities
        and request.execution_mode is not ExecutionMode.VISUAL
        and not request.visual_only
    )
    probe = (
        browser_probe
        if browser_probe is not None
        else inspect_browser_runtime(launch_probe=not optional_browser)
        if browser_requested
        else {}
    )
    desk = (
        desktop_probe
        if desktop_probe is not None
        else inspect_desktop_runtime(skip_live_probe=optional_visual)
        if visual_requested
        else {}
    )
    isolation = bool(probe.get("isolation") or probe.get("fixture_isolation"))
    browser_available = bool(
        probe.get("installed") and probe.get("chromium") and isolation and probe.get("operational")
    )
    image_ok = bool(desk.get("image_understanding"))
    deps_ok = bool(desk.get("docker") and desk.get("image"))
    isolation_ok = bool(desk.get("isolation"))
    session_ok = bool(desk.get("operational"))
    visual_available = bool(image_ok and deps_ok and isolation_ok)
    visual_authorized = bool(
        policy.allow_visual and ExecutionMode.VISUAL in policy.supported_modalities
    )
    blocked_reason = None if isolation else str(probe.get("reason") or "isolation not configured")
    if visual_requested and not visual_available:
        blocked_reason = str(desk.get("reason") or "visual desktop is not operational")
    return CapabilityManifest(
        programmatic=CapabilityState(
            available=True,
            enabled=not request.visual_only and ExecutionMode.PROGRAMMATIC in allowed,
            authorized=True,
        ),
        browser=CapabilityState(
            available=browser_available,
            enabled=(
                browser_requested and not request.visual_only and ExecutionMode.BROWSER in allowed
            ),
            authorized=ExecutionMode.BROWSER in policy.supported_modalities,
        ),
        visual=CapabilityState(
            available=visual_available,
            enabled=visual_requested and ExecutionMode.VISUAL in allowed,
            authorized=visual_authorized,
        ),
        research=CapabilityState(
            available=True,
            enabled=(
                research_requested
                and not request.visual_only
                and ExecutionMode.PROGRAMMATIC in allowed
            ),
            authorized=policy.allow_research,
        ),
        isolation_configured=isolation,
        isolation_blocked_reason=blocked_reason,
        visual_only=request.visual_only,
        image_understanding=image_ok,
        desktop_dependencies=deps_ok,
        graphical_session=session_ok,
        visual_observation=(
            visual_requested
            and ExecutionMode.VISUAL in allowed
            and visual_available
            and visual_authorized
        ),
        visual_interaction=bool(
            visual_requested
            and ExecutionMode.VISUAL in allowed
            and visual_available
            and visual_authorized
            and policy.allow_desktop_interaction
        ),
    )


def enforce_requested_capabilities(
    manifest: CapabilityManifest, *, required_capabilities: set[str] | None = None
) -> None:
    required = required_capabilities
    if required is None:
        required = {
            name for name in ("browser", "visual", "research") if getattr(manifest, name).enabled
        }
    if "visual" in required and not manifest.visual.authorized:
        raise UnsupportedExecutionError(
            "visual execution is not authorized by policy",
            code="visual_not_authorized",
        )
    if "visual" in required and not manifest.visual.available:
        raise UnsupportedExecutionError(
            manifest.isolation_blocked_reason or "visual desktop is not operational",
            code="capability_unavailable",
        )
    if "browser" in required and not manifest.isolation_configured:
        raise UnsupportedExecutionError(
            manifest.isolation_blocked_reason or "browser isolation is not configured",
            code="browser_isolation_blocked",
        )
    if "browser" in required and not manifest.browser.authorized:
        raise UnsupportedExecutionError(
            "browser execution is not authorized by policy",
            code="browser_not_authorized",
        )
    if "browser" in required and not manifest.browser.available:
        raise UnsupportedExecutionError(
            manifest.isolation_blocked_reason or "browser runtime is not available",
            code="capability_unavailable",
        )
    if "research" in required and not manifest.research.authorized:
        raise UnsupportedExecutionError(
            "research is not authorized by policy",
            code="research_not_authorized",
        )
