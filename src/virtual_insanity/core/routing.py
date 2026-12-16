"""Validated modality decisions for the existing tool execution boundary."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from virtual_insanity.core.capabilities import CapabilityManifest
from virtual_insanity.core.contracts import ExecutionMode
from virtual_insanity.core.errors import UnsupportedExecutionError
from virtual_insanity.tools.registry import RESEARCH_TOOLS, ToolSpec

MAX_MODALITY_SWITCHES = 3


class RouteReason(StrEnum):
    INITIAL_TOOL = "initial_tool"
    SAME_MODALITY = "same_modality"
    REQUIRED_CAPABILITY = "required_capability"
    MODEL_PREFERRED_TOOL = "model_preferred_tool"


class RoutingDecision(BaseModel):
    """A tool proposal's modality, checked against trusted mission authority."""

    model_config = ConfigDict(extra="forbid")

    selected_modality: ExecutionMode
    mission_requirement: str = Field(min_length=1, max_length=64)
    reason_code: RouteReason
    required_tools: tuple[str, ...] = Field(min_length=1)
    evidence_dependencies: tuple[str, ...] = ()
    previous_modality: ExecutionMode | None = None
    session_started: bool = False
    fallback_eligible: bool = False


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
    # A return to the modality used immediately before the current one is allowed
    # once for a genuine handoff, but repeated A-B-A-B oscillation is blocked.
    if switching and len(transitions) >= 2 and transitions[-2:] == (selected, previous_modality):
        raise UnsupportedExecutionError(
            "repeated modality oscillation", code="modality_oscillation"
        )
    requirement = "research" if spec.tool_id in RESEARCH_TOOLS else selected.value
    if previous_modality is None:
        reason = RouteReason.INITIAL_TOOL
    elif not switching:
        reason = RouteReason.SAME_MODALITY
    elif requirement in required_capabilities:
        reason = RouteReason.REQUIRED_CAPABILITY
    else:
        reason = RouteReason.MODEL_PREFERRED_TOOL
    return RoutingDecision(
        selected_modality=selected,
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
            and len(manifest.enabled_modalities()) > 1
        ),
    )
