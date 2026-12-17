"""Validated modality decisions for the existing tool execution boundary."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from virtual_insanity.core.capabilities import CapabilityManifest
from virtual_insanity.core.contracts import ExecutionMode
from virtual_insanity.core.errors import UnsupportedExecutionError
from virtual_insanity.tools.registry import RESEARCH_TOOLS, ToolSpec

MAX_MODALITY_SWITCHES = 3
MAX_ATTEMPTED_MODALITY_SWITCHES = 6


class RouteReason(StrEnum):
    INITIAL_TOOL = "initial_tool"
    SINGLE_MODALITY_FIRST = "single_modality_first"
    SAME_MODALITY = "same_modality"
    REQUIRED_CAPABILITY = "required_capability"
    RECOVERY_FALLBACK = "recovery_fallback"
    MODEL_PREFERRED_TOOL = "model_preferred_tool"


class InitialModalityRecommendation(BaseModel):
    """Deterministic initial modality preference before model tool selection."""

    model_config = ConfigDict(extra="forbid")

    recommended_modality: ExecutionMode
    reason: str = Field(min_length=1, max_length=64)
    hybrid_expected: bool = False
    allowed_modalities: tuple[ExecutionMode, ...] = Field(min_length=1)


def recommend_initial_modality(
    *,
    manifest: CapabilityManifest,
    required_capabilities: tuple[str, ...],
    has_workspace_inputs: bool = False,
) -> InitialModalityRecommendation:
    """Prefer the simplest sufficient modality without adding an LLM router."""

    enabled = manifest.enabled_modalities()
    if not enabled:
        raise UnsupportedExecutionError(
            "no execution modality is authorized and available",
            code="capability_unavailable",
        )
    ordered_enabled = tuple(
        mode
        for mode in (ExecutionMode.PROGRAMMATIC, ExecutionMode.BROWSER, ExecutionMode.VISUAL)
        if mode in enabled
    )
    if len(ordered_enabled) == 1:
        return InitialModalityRecommendation(
            recommended_modality=ordered_enabled[0],
            reason="single_modality_required",
            hybrid_expected=False,
            allowed_modalities=ordered_enabled,
        )
    required_modes = {
        ExecutionMode(cap)
        for cap in required_capabilities
        if cap in {mode.value for mode in ExecutionMode}
    }
    if len(required_modes) == 1:
        sole = next(iter(required_modes))
        if (
            sole is ExecutionMode.VISUAL
            and has_workspace_inputs
            and ExecutionMode.PROGRAMMATIC in enabled
        ):
            return InitialModalityRecommendation(
                recommended_modality=ExecutionMode.PROGRAMMATIC,
                reason="hybrid_programmatic_first",
                hybrid_expected=True,
                allowed_modalities=ordered_enabled,
            )
        reason_map = {
            ExecutionMode.PROGRAMMATIC: "programmatic_first",
            ExecutionMode.BROWSER: "browser_required",
            ExecutionMode.VISUAL: "visual_required",
        }
        return InitialModalityRecommendation(
            recommended_modality=sole,
            reason=reason_map[sole],
            hybrid_expected="research" in required_capabilities
            and sole is not ExecutionMode.PROGRAMMATIC,
            allowed_modalities=ordered_enabled,
        )
    if len(required_modes) > 1:
        if has_workspace_inputs and ExecutionMode.PROGRAMMATIC in required_modes:
            chosen, reason = ExecutionMode.PROGRAMMATIC, "hybrid_programmatic_first"
        elif ExecutionMode.BROWSER in required_modes:
            chosen, reason = ExecutionMode.BROWSER, "hybrid_browser_first"
        elif ExecutionMode.PROGRAMMATIC in required_modes:
            chosen, reason = ExecutionMode.PROGRAMMATIC, "hybrid_programmatic_first"
        else:
            chosen, reason = ExecutionMode.VISUAL, "hybrid_visual_first"
        return InitialModalityRecommendation(
            recommended_modality=chosen,
            reason=reason,
            hybrid_expected=True,
            allowed_modalities=ordered_enabled,
        )
    if ExecutionMode.PROGRAMMATIC in enabled:
        return InitialModalityRecommendation(
            recommended_modality=ExecutionMode.PROGRAMMATIC,
            reason="programmatic_first",
            hybrid_expected=False,
            allowed_modalities=ordered_enabled,
        )
    if ExecutionMode.BROWSER in enabled:
        return InitialModalityRecommendation(
            recommended_modality=ExecutionMode.BROWSER,
            reason="browser_first",
            hybrid_expected=False,
            allowed_modalities=ordered_enabled,
        )
    return InitialModalityRecommendation(
        recommended_modality=ExecutionMode.VISUAL,
        reason="visual_first",
        hybrid_expected=False,
        allowed_modalities=ordered_enabled,
    )


class RoutingDecision(BaseModel):
    """A tool proposal's modality, checked against trusted mission authority."""

    model_config = ConfigDict(extra="forbid")

    selected_modality: ExecutionMode
    recommended_modality: ExecutionMode | None = None
    mission_requirement: str = Field(min_length=1, max_length=64)
    reason_code: RouteReason
    required_tools: tuple[str, ...] = Field(min_length=1)
    evidence_dependencies: tuple[str, ...] = ()
    previous_modality: ExecutionMode | None = None
    session_started: bool = False
    fallback_eligible: bool = False
    transition_attempted: bool = False


def decide_route(
    spec: ToolSpec,
    *,
    manifest: CapabilityManifest,
    required_capabilities: tuple[str, ...],
    previous_modality: ExecutionMode | None,
    transitions: tuple[ExecutionMode, ...],
    remaining_tool_calls: int,
    evidence_dependencies: tuple[str, ...] = (),
    session_started: bool = False,
    recommended_modality: ExecutionMode | None = None,
    attempted_transitions: tuple[ExecutionMode, ...] = (),
    last_error_class: str | None = None,
) -> RoutingDecision:
    """Validate the model's tool preference; it cannot change available authority."""

    selected = spec.modality
    if selected not in manifest.enabled_modalities():
        raise UnsupportedExecutionError(
            f"{selected.value} is unavailable or not authorized for this mission",
            code="capability_unavailable",
        )
    if spec.tool_id in RESEARCH_TOOLS and not manifest.research.ready():
        raise UnsupportedExecutionError(
            "research is unavailable or not authorized for this mission",
            code="research_not_authorized",
        )
    if remaining_tool_calls <= 0:
        raise UnsupportedExecutionError("tool-call budget exhausted", code="budget_exceeded")
    switching = previous_modality is not None and selected != previous_modality
    if switching and len(transitions) >= MAX_MODALITY_SWITCHES:
        raise UnsupportedExecutionError(
            "modality-switch budget exhausted", code="modality_switch_exhausted"
        )
    if switching and len(attempted_transitions) >= MAX_ATTEMPTED_MODALITY_SWITCHES:
        raise UnsupportedExecutionError(
            "attempted modality-switch budget exhausted", code="modality_switch_exhausted"
        )
    # A return to the modality used immediately before the current one is allowed
    # once for a genuine handoff, but repeated A-B-A-B oscillation is blocked.
    if switching and len(transitions) >= 2 and transitions[-2:] == (selected, previous_modality):
        raise UnsupportedExecutionError(
            "repeated modality oscillation", code="modality_oscillation"
        )
    requirement = "research" if spec.tool_id in RESEARCH_TOOLS else selected.value
    if previous_modality is None:
        if recommended_modality is not None and selected is recommended_modality:
            reason = RouteReason.SINGLE_MODALITY_FIRST
        else:
            reason = RouteReason.INITIAL_TOOL
    elif not switching:
        reason = RouteReason.SAME_MODALITY
    elif last_error_class:
        reason = RouteReason.RECOVERY_FALLBACK
    elif requirement in required_capabilities:
        reason = RouteReason.REQUIRED_CAPABILITY
    else:
        reason = RouteReason.MODEL_PREFERRED_TOOL
    return RoutingDecision(
        selected_modality=selected,
        recommended_modality=recommended_modality,
        mission_requirement=requirement,
        reason_code=reason,
        required_tools=(spec.tool_id,),
        evidence_dependencies=evidence_dependencies,
        previous_modality=previous_modality,
        session_started=session_started or selected is ExecutionMode.PROGRAMMATIC,
        fallback_eligible=(
            not manifest.visual_only
            and remaining_tool_calls > 1
            and len(transitions) < MAX_MODALITY_SWITCHES
            and len(attempted_transitions) < MAX_ATTEMPTED_MODALITY_SWITCHES
            and len(manifest.enabled_modalities()) > 1
        ),
        transition_attempted=switching,
    )
