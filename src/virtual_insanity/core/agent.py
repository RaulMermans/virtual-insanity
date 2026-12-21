"""Bounded LangGraph agent: propose, authorize, execute, verify, recover."""

from __future__ import annotations

import hashlib
import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, cast

from langchain_core.runnables import RunnableConfig
from langgraph.errors import GraphRecursionError
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from virtual_insanity.core.capabilities import (
    CapabilityManifest,
    build_manifest,
    enforce_requested_capabilities,
)
from virtual_insanity.core.context import pack_model_context
from virtual_insanity.core.contracts import (
    ActionRequest,
    AnswerAcceptance,
    ArtifactRef,
    ExecutionMode,
    FinishDisposition,
    MissionError,
    MissionRequest,
    MissionResult,
    OutputContract,
    PermissionClass,
    TerminalStatus,
    VerificationStatus,
)
from virtual_insanity.core.errors import (
    AuthorizationError,
    BudgetExceededError,
    InvalidModelResponseError,
    ProviderError,
    ToolError,
    TraceStorageError,
    UnsupportedExecutionError,
    VirtualInsanityError,
    WorkspaceError,
    canonical_error_class,
)
from virtual_insanity.core.limits import bounded_timeout, deadline_monotonic, ensure_deadline
from virtual_insanity.core.output import apply_output_contract
from virtual_insanity.core.plan import (
    MissionPlan,
    parse_mission_plan,
    prioritize_tool_ids,
    ready_subgoal_ids,
    structural_subgoal_complete,
    validate_plan_capabilities,
)
from virtual_insanity.core.progress import MAX_REPLANS, detect_no_progress
from virtual_insanity.core.routing import decide_route, recommend_initial_modality
from virtual_insanity.core.state import GraphState
from virtual_insanity.core.verification import (
    evaluate_runtime_finish,
    try_runtime_owned_completion,
    verify_finish,
)
from virtual_insanity.core.working_state import derive_working_state, mission_working_state
from virtual_insanity.execution.policy import ExecutionPolicy, authorize_action, load_policy
from virtual_insanity.models.base import ModelCompletion, ModelProvider, ModelRequest
from virtual_insanity.models.protocol import ActionProtocol, parse_protocol
from virtual_insanity.observability.events import EventType, TraceEvent
from virtual_insanity.observability.local_sink import TraceSink
from virtual_insanity.privacy import apply_external_telemetry_restrictions
from virtual_insanity.research.gateway import ResearchBudget
from virtual_insanity.tools.io import ToolContext
from virtual_insanity.tools.isolated import terminate_workspace
from virtual_insanity.tools.registry import (
    CONTENT_TOOLS,
    execute_tool,
    get_registry,
    select_tools,
    tool_cards,
)
from virtual_insanity.workspace import (
    Workspace,
    WorkspaceLimits,
    create_workspace,
    export_artifacts,
    verify_artifacts,
)

INIT_NODE = "initialize"
PLAN_NODE = "plan"
REASON_NODE = "reason"
AUTHORIZE_NODE = "authorize"
EXECUTE_NODE = "execute"
OBSERVE_NODE = "observe"
VERIFY_NODE = "verify"
RECOVER_NODE = "recover"
FINALIZE_NODE = "finalize"
MAX_RECOVERY_ATTEMPTS = 2
MAX_RUNTIME_INTERVENTIONS = 2
MAX_PROTOCOL_REPAIRS = 4
COMPLETION_RESERVE_TOKENS = 8_000
COMPLETION_RESERVE_STEPS = 2
# Thinking models need tens of seconds per call; keep the last quarter of the time to answer.
FINAL_TURN_SHARE = 0.25
BROWSER_RECOVERY_ATTEMPTS = 6
AGENT_RECURSION_CEILING = 256
_VISUAL_ENTRY_TOOLS = frozenset({"desktop_observe", "desktop_import_file"})
_DESKTOP_SCOPED_ERRORS = frozenset(
    {
        "stale_element",
        "element_not_found",
        "invalid_coordinates",
        "desktop_error",
        "wrong_field_context",
        "empty_document_save_blocked",
        "duplicate_desktop_action",
        "uncertain_desktop_action",
        "invalid_model_response",
    }
)
_BROWSER_RECOVERY = frozenset(
    {
        "stale_element",
        "element_not_found",
        "download_rejected",
        "navigation_blocked",
        "false_unavailable",
        "invalid_coordinates",
        "desktop_error",
        "wrong_field_context",
        "empty_document_save_blocked",
        "duplicate_desktop_action",
        "uncertain_desktop_action",
        "runtime_eval_discrepancy",
    }
)
Route = Literal[
    "plan",
    "reason",
    "authorize",
    "execute",
    "observe",
    "verify",
    "recover",
    "finalize",
]


def _now() -> datetime:
    return datetime.now(UTC)


def _sink(config: RunnableConfig) -> TraceSink:
    configurable = config.get("configurable") or {}
    sink = configurable.get("trace_sink")
    if sink is None:
        raise TraceStorageError("trace sink missing from graph config")
    return cast(TraceSink, sink)


def _provider(config: RunnableConfig) -> ModelProvider:
    configurable = config.get("configurable") or {}
    provider = configurable.get("provider")
    if provider is None:
        raise ProviderError("model provider missing from graph config")
    return cast(ModelProvider, provider)


def _policy(config: RunnableConfig) -> ExecutionPolicy:
    configurable = config.get("configurable") or {}
    policy = configurable.get("policy")
    return cast(ExecutionPolicy, policy) if policy is not None else load_policy()


def _workspace(config: RunnableConfig) -> Workspace | None:
    configurable = config.get("configurable") or {}
    workspace = configurable.get("workspace")
    return cast(Workspace, workspace) if workspace is not None else None


def _write_allowed(config: RunnableConfig) -> bool:
    configurable = config.get("configurable") or {}
    return bool(configurable.get("workspace_write"))


def _acceptance(config: RunnableConfig) -> AnswerAcceptance | None:
    configurable = config.get("configurable") or {}
    raw = configurable.get("acceptance")
    return raw if isinstance(raw, AnswerAcceptance) else None


def _grader_id(config: RunnableConfig) -> str | None:
    configurable = config.get("configurable") or {}
    raw = configurable.get("grader_id")
    return raw if isinstance(raw, str) else None


def _provider_protocol(provider: ModelProvider) -> ActionProtocol:
    raw = getattr(provider, "action_protocol", ActionProtocol.JSON_V2)
    try:
        return parse_protocol(raw)
    except ValueError:
        return ActionProtocol.JSON_V2


def _working_state_enabled(config: RunnableConfig) -> bool:
    configurable = config.get("configurable") or {}
    return bool(configurable.get("working_state"))


def _execution_strategy(config: RunnableConfig) -> str:
    configurable = config.get("configurable") or {}
    raw = configurable.get("execution_strategy")
    return raw if raw in {"react", "plan_execute"} else "react"


def _conversation_continuity(config: RunnableConfig) -> bool:
    configurable = config.get("configurable") or {}
    return bool(configurable.get("conversation_continuity"))


def _progress_recovery(config: RunnableConfig) -> bool:
    configurable = config.get("configurable") or {}
    return bool(configurable.get("progress_recovery"))


def _plan_from_state(state: GraphState) -> MissionPlan | None:
    raw = state.get("mission_plan")
    if not isinstance(raw, dict):
        return None
    try:
        return MissionPlan.model_validate(raw)
    except Exception:
        return None


def _active_subgoal(state: GraphState) -> Any:
    plan = _plan_from_state(state)
    if plan is None:
        return None
    active_id = state.get("active_subgoal_id")
    return next((item for item in plan.subgoals if item.id == active_id), None)


def _sync_subgoals(
    state: GraphState,
    observations: list[dict[str, Any]],
    artifacts: list[dict[str, Any]],
) -> dict[str, Any]:
    plan = _plan_from_state(state)
    if plan is None:
        return {}
    verified = list(state.get("verified_subgoal_completion") or [])
    for item in plan.subgoals:
        if item.id in verified:
            continue
        if structural_subgoal_complete(item, observations=observations, artifacts=artifacts):
            verified.append(item.id)
    ready = ready_subgoal_ids(plan, set(verified))
    return {
        "verified_subgoal_completion": verified,
        "active_subgoal_id": ready[0] if ready else None,
    }


def _should_replan(state: GraphState) -> bool:
    if state.get("execution_strategy") != "plan_execute":
        return False
    if int(state.get("replan_count") or 0) >= MAX_REPLANS:
        return False
    code = state.get("last_error_class")
    if code == "invalid_plan":
        return True
    if not state.get("progress_recovery"):
        return False
    return code in {"no_progress", "stalled_actions"}


def _output_schema(config: RunnableConfig) -> OutputContract | None:
    configurable = config.get("configurable") or {}
    raw = configurable.get("output_schema")
    return raw if isinstance(raw, OutputContract) else None


def _manifest(config: RunnableConfig) -> CapabilityManifest | None:
    configurable = config.get("configurable") or {}
    raw = configurable.get("capabilities")
    return raw if isinstance(raw, CapabilityManifest) else None


def _browser(config: RunnableConfig) -> object | None:
    configurable = config.get("configurable") or {}
    return configurable.get("vi_browser_session")


def _desktop(config: RunnableConfig) -> object | None:
    configurable = config.get("configurable") or {}
    return configurable.get("vi_desktop_session")


def _start_lazy_session(
    modality: ExecutionMode, config: RunnableConfig, *, deadline: float
) -> None:
    """Start an authorized worker only when its first tool is about to execute."""

    configurable = config.get("configurable") or {}
    if not configurable.get("lazy_sessions"):
        return
    workspace = _workspace(config)
    request = configurable.get("mission_request")
    if workspace is None or not isinstance(request, MissionRequest):
        raise ToolError("session startup context missing", code="capability_unavailable")
    manifest = _manifest(config)
    if manifest is None or modality not in manifest.enabled_modalities():
        raise ToolError("modality is unavailable", code="capability_unavailable")
    if modality is ExecutionMode.BROWSER and getattr(workspace, "browser_session", None) is None:
        if not request.fixture_root:
            raise ToolError("browser fixture root missing", code="browser_isolation_blocked")
        from virtual_insanity.browser.session import BrowserSession

        browser = BrowserSession()
        workspace.browser_session = browser  # type: ignore[attr-defined]
        start_t = time.monotonic()
        browser.start(request.fixture_root, timeout_seconds=ensure_deadline(deadline))
        _emit(
            config,
            run_id=request.require_run_id(),
            event_type=EventType.BROWSER_STARTED,
            status="started",
            modality=ExecutionMode.BROWSER.value,
            workspace_id=workspace.mission_id,
            duration_ms=round((time.monotonic() - start_t) * 1000, 3),
        )
    elif modality is ExecutionMode.VISUAL and getattr(workspace, "desktop_session", None) is None:
        from virtual_insanity.desktop.session import DesktopSession

        root = cast(Path, configurable["data_root"])
        record = None
        if os.environ.get("VI_VISUAL_RECORD", "").lower() in {"1", "true", "yes"}:
            record = root / "visual" / request.require_run_id()
        desktop = DesktopSession()
        desktop.configure_mission_guard(
            objective=request.objective,
            require_nonempty_document=(
                True
                if (
                    request.acceptance is not None
                    and bool(request.acceptance.required_artifact_contains)
                )
                else None
            ),
        )
        workspace.desktop_session = desktop  # type: ignore[attr-defined]
        start_t = time.monotonic()
        started = desktop.start(
            apps=list(request.visual_apps or ["fixture"]),
            mission=request.visual_mission or "click",
            layout_seed=request.visual_layout_seed,
            timeout_seconds=ensure_deadline(deadline),
            record_dir=record,
            staging_dir=workspace.root / "private" / "desktop",
        )
        _emit(
            config,
            run_id=request.require_run_id(),
            event_type=EventType.DESKTOP_STARTED,
            status="started",
            modality=ExecutionMode.VISUAL.value,
            workspace_id=workspace.mission_id,
            screenshot_ref=str(started.get("observation_id")),
            observation_generation=int(started.get("generation") or 0),
            model_id=desktop.vision_model,
            duration_ms=round((time.monotonic() - start_t) * 1000, 3),
        )


def _enabled_modalities(config: RunnableConfig) -> set[ExecutionMode]:
    manifest = _manifest(config)
    if manifest is not None:
        return manifest.enabled_modalities()
    return {ExecutionMode.PROGRAMMATIC}


def _research_enabled(config: RunnableConfig) -> bool:
    manifest = _manifest(config)
    return bool(manifest is not None and manifest.research.ready())


def _research_budget(config: RunnableConfig) -> ResearchBudget | None:
    configurable = config.get("configurable") or {}
    budget = configurable.get("research_budget")
    return budget if isinstance(budget, ResearchBudget) else None


def _research_visible(config: RunnableConfig) -> bool:
    # Spent research calls can only fail; hide them so the model finishes from evidence.
    budget = _research_budget(config)
    exhausted = budget is not None and (
        budget.used >= budget.max_requests or budget.http_used >= budget.max_http_requests
    )
    return _research_enabled(config) and not exhausted


def _runtime_evaluator_enabled(config: RunnableConfig) -> bool:
    configurable = config.get("configurable") or {}
    if "runtime_evaluator" in configurable:
        return bool(configurable["runtime_evaluator"])
    return os.environ.get("VI_RUNTIME_EVALUATOR", "0").lower() in {"1", "true", "yes"}


def _desktop_transfer_enabled(config: RunnableConfig) -> bool:
    configurable = config.get("configurable") or {}
    return bool(configurable.get("desktop_transfer"))


def _pending_finalization_tools(
    visible: dict[str, Any], state: GraphState, config: RunnableConfig
) -> list[str]:
    observations = list(state.get("observations") or [])
    ok_tools = {str(item.get("tool_id") or "") for item in observations if item.get("ok") is True}
    pending: list[str] = []
    if (
        _desktop_transfer_enabled(config)
        and _write_allowed(config)
        and "desktop_export_file" in visible
        and "desktop_export_file" not in ok_tools
        and any(t.startswith("desktop_") for t in ok_tools)
    ):
        pending.append("desktop_export_file")
    schema = _output_schema(config)
    needs_artifact = (schema is not None and bool(schema.artifact_fields)) or bool(
        state.get("required_artifact_fields")
    )
    if needs_artifact and not list(state.get("artifacts") or []) and "artifact_write" in visible:
        pending.append("artifact_write")
    pending.append("finish")
    return pending


def _completion_reserve_active(
    state: GraphState, remaining_tokens: int, remaining_steps: int
) -> bool:
    max_tokens = int(state.get("max_tokens") or 0)
    token_reserve = (
        bool(state.get("tokens_usage_known", True))
        and max_tokens >= 20_000
        and remaining_tokens <= COMPLETION_RESERVE_TOKENS
    )
    step_reserve = int(state.get("max_steps") or 0) >= 6 and remaining_steps <= (
        COMPLETION_RESERVE_STEPS
    )
    return token_reserve or step_reserve


def _phase_scoped_tools(
    visible: dict[str, Any],
    state: GraphState,
    config: RunnableConfig,
    *,
    reserve_active: bool = False,
    pending_finalization: list[str] | None = None,
) -> dict[str, Any]:
    """Return an execution-phase subset of already-authorized visible tools.

    Never expands authority beyond ``visible``. Always expands back to full
    ``visible`` when recovering from any error so recovery is never blocked.
    """
    last_err = state.get("last_error_class")
    if last_err and last_err not in _DESKTOP_SCOPED_ERRORS:
        return visible

    observations = list(state.get("observations") or [])
    ok_tools = [str(item.get("tool_id") or "") for item in observations if item.get("ok") is True]
    has_desktop_ok = any(t.startswith("desktop_") for t in ok_tools)
    has_prog_ok = any(
        not t.startswith("desktop_") and not t.startswith("browser_") and not t.startswith("web_")
        for t in ok_tools
    )

    if reserve_active and pending_finalization:
        keep_ids = {t for t in pending_finalization if t in visible}
        if has_desktop_ok and "desktop_observe" in visible:
            keep_ids.add("desktop_observe")
        if keep_ids:
            return {tid: visible[tid] for tid in visible if tid in keep_ids}

    enabled = _enabled_modalities(config)
    if ExecutionMode.VISUAL not in enabled or ExecutionMode.PROGRAMMATIC not in enabled:
        return visible

    # Programmatic-before-visual: expose programmatic tools + visual entry tools only.
    if not has_desktop_ok and state.get("recommended_modality") == "programmatic":
        scoped = {
            tid: spec
            for tid, spec in visible.items()
            if not tid.startswith("desktop_") or tid in _VISUAL_ENTRY_TOOLS
        }
        return scoped or visible

    # Visual phase after programmatic phase already produced evidence:
    # keep all visual/desktop tools (including import/export); hide unrelated programmatic schemas.
    if has_desktop_ok and has_prog_ok and ok_tools and ok_tools[-1].startswith("desktop_"):
        scoped = {tid: spec for tid, spec in visible.items() if tid.startswith("desktop_")}
        return scoped or visible

    return visible


def _estimate_tool_schema_tokens(cards: list[dict[str, Any]], *, protocol: str) -> int:
    if protocol == ActionProtocol.OLLAMA_TOOLS.value:
        from virtual_insanity.models.protocol import native_tool_definitions

        serialized = json.dumps(native_tool_definitions(cards), default=str)
    else:
        serialized = json.dumps(cards, default=str)
    return max(1, round(len(serialized) / 3.5))


def _visible_tools(state: GraphState, config: RunnableConfig) -> dict[str, Any]:
    policy = _policy(config)
    workspace = _workspace(config)
    suffixes = None
    if workspace is not None:
        suffixes = {Path(item.name).suffix.lower() for item in workspace.files.values()}
    return select_tools(
        supported_tools=list(policy.supported_tools),
        modality=None,
        workspace_present=workspace is not None,
        write_allowed=_write_allowed(config),
        allow_workspace_write=policy.allow_workspace_write,
        enabled_modalities=_enabled_modalities(config),
        research_enabled=_research_visible(config),
        desktop_transfer_enabled=_desktop_transfer_enabled(config),
        workspace_suffixes=suffixes,
    )


def _unused_content_tools(state: GraphState, config: RunnableConfig) -> list[str]:
    visible = _visible_tools(state, config)
    used = {str(item.get("tool_id") or "") for item in (state.get("observations") or [])}
    return [tool_id for tool_id in visible if tool_id in CONTENT_TOOLS and tool_id not in used]


def _capability_payload(config: RunnableConfig) -> dict[str, Any]:
    from virtual_insanity.tools.audio import audio_status

    browser_on = ExecutionMode.BROWSER in _enabled_modalities(config)
    research_on = _research_enabled(config)
    audio_ready = bool(audio_status().get("ready"))
    return {
        "programmatic": ExecutionMode.PROGRAMMATIC in _enabled_modalities(config),
        "browser": browser_on,
        "browser_runtime": browser_on,
        "browser_enabled": browser_on,
        "fixture_navigation": browser_on,
        "public_internet": False,
        "controlled_research": research_on,
        "research_enabled": research_on,
        "local_transcription": audio_ready,
        "visual": ExecutionMode.VISUAL in _enabled_modalities(config),
        "visual_observation": ExecutionMode.VISUAL in _enabled_modalities(config),
        "visual_interaction": ExecutionMode.VISUAL in _enabled_modalities(config),
        "browser_actions": {
            "navigate": browser_on,
            "observe": browser_on,
            "click": browser_on,
            "extract": browser_on,
            "back": browser_on,
            "download": browser_on,
            "javascript": False,
            "open_internet": False,
        },
    }


def _finish_defer_detail(code: str, state: GraphState, config: RunnableConfig) -> str:
    if code == "false_unavailable":
        unused = _unused_content_tools(state, config)
        if unused:
            listed = ", ".join(unused)
            return f"listed tools are available ({listed}); use them before finishing unavailable"
        return "browser is enabled; use listed browser_* tools then finish with an answer"
    schema = _output_schema(config)
    if schema is not None and schema.artifact_fields and not list(state.get("artifacts") or []):
        return "output contract requires an artifact_write before finish"
    return "missing evidence"


def _last_turn(state: GraphState, turns: int = COMPLETION_RESERVE_STEPS) -> bool:
    """True within the last ``turns`` model calls any step, model-call or tool budget allows.

    Two turns, not one: a malformed final response still leaves one call to finish.
    """
    return (
        int(state["max_steps"]) - int(state.get("steps_executed", 0)) <= turns
        or int(state["max_model_calls"]) - int(state.get("model_calls", 0)) <= turns
        or int(state["max_tool_calls"]) - int(state.get("tool_calls", 0)) <= 0
        or float(state["deadline_monotonic"]) - time.monotonic()
        <= FINAL_TURN_SHARE * float(state.get("timeout_seconds") or 0.0)
    )


def _should_defer_finish(
    state: GraphState, proposal: dict[str, Any], config: RunnableConfig
) -> bool:
    if _last_turn(state):
        return False  # a deferred last turn would end the mission with no answer at all
    counts = dict(state.get("recovery_counts") or {})
    required = set((config.get("configurable") or {}).get("required_capabilities") or ())
    unused = _unused_content_tools(state, config)
    if unused and (
        proposal.get("unsupported")
        or proposal.get("disposition") == FinishDisposition.CAPABILITY_UNAVAILABLE.value
    ):
        return int(counts.get("false_unavailable", 0)) < 1
    if proposal.get("unsupported"):
        return False
    if proposal.get("disposition") in {
        FinishDisposition.CAPABILITY_UNAVAILABLE.value,
        FinishDisposition.EXECUTION_BLOCKED.value,
        FinishDisposition.INSUFFICIENT_EVIDENCE.value,
    }:
        return False
    schema = _output_schema(config)
    if schema is not None and schema.artifact_fields and not list(state.get("artifacts") or []):
        return int(counts.get("missing_evidence", 0)) < 2
    if list(state.get("required_artifact_fields") or []) and not list(state.get("artifacts") or []):
        return int(counts.get("missing_evidence", 0)) < 2
    if "browser" in required and not any(
        item.get("ok") is True and str(item.get("tool_id") or "").startswith("browser_")
        for item in (state.get("observations") or [])
    ):
        return int(counts.get("missing_evidence", 0)) < 2
    if "research" in required and not any(
        item.get("ok") is True and str(item.get("tool_id") or "").startswith("web_")
        for item in (state.get("observations") or [])
    ):
        return int(counts.get("missing_evidence", 0)) < 2
    if "visual" in required and not any(
        item.get("ok") is True and str(item.get("tool_id") or "").startswith("desktop_")
        for item in (state.get("observations") or [])
    ):
        return int(counts.get("missing_evidence", 0)) < 2
    if list(state.get("observations") or []):
        return False
    if not state.get("workspace_has_inputs"):
        return False
    return int(counts.get("missing_evidence", 0)) < 1


def _evidence_value(evidence: list[dict[str, Any]], kind: str) -> bool | None:
    for item in evidence:
        if item.get("kind") == kind:
            raw = item.get("ok")
            if isinstance(raw, bool) or raw is None:
                return raw
    return None


def _emit(config: RunnableConfig, **kwargs: Any) -> None:
    if "error_class" in kwargs:
        kwargs["error_class"] = canonical_error_class(kwargs.get("error_class"))
    _sink(config).emit(TraceEvent(**kwargs))


def _fail(
    state: GraphState,
    code: str,
    message: str,
    status: str = TerminalStatus.FAILED.value,
) -> GraphState:
    return {
        "status": status,
        "continue_loop": False,
        "error": {"code": code, "message": message},
        "last_error_class": code,
        "verification_status": VerificationStatus.UNVERIFIED.value,
    }


def _accumulate_usage(state: GraphState, completion: ModelCompletion) -> tuple[int, bool]:
    used = int(state.get("tokens_used", 0))
    known = bool(state.get("tokens_usage_known", True))
    if completion.usage_known and completion.prompt_tokens is not None:
        used += completion.prompt_tokens + int(completion.completion_tokens or 0)
        return used, known
    if not completion.usage_known:
        return used, False
    return used, known


def _fingerprint(tool_id: str, arguments: dict[str, Any]) -> str:
    blob = json.dumps({"tool_id": tool_id, "arguments": arguments}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _trace_tool_id(tool_id: str) -> str:
    return tool_id if tool_id in get_registry() else "unregistered_tool"


def initialize(state: GraphState, config: RunnableConfig) -> GraphState:
    run_id = state["run_id"]
    _emit(config, run_id=run_id, event_type=EventType.GRAPH_STARTED, status="started")
    _emit(
        config,
        run_id=run_id,
        event_type=EventType.NODE_STARTED,
        status="started",
        node_id=INIT_NODE,
    )
    try:
        ensure_deadline(float(state["deadline_monotonic"]))
    except BudgetExceededError as exc:
        return _fail(state, exc.code, str(exc))
    policy = _policy(config)
    if not policy.allow_non_dry_run:
        raise UnsupportedExecutionError(
            "live execution is not implemented; rerun with --dry-run",
            code="live_execution_blocked",
        )
    provider = _provider(config)
    identity = provider.describe()
    workspace = _workspace(config)
    capabilities = (
        ["programmatic_read"] if ExecutionMode.PROGRAMMATIC in _enabled_modalities(config) else []
    )
    if _write_allowed(config):
        capabilities.append("workspace_write")
    if ExecutionMode.BROWSER in _enabled_modalities(config):
        capabilities.append("browser")
    if ExecutionMode.VISUAL in _enabled_modalities(config):
        capabilities.append("visual")
    if _research_enabled(config):
        capabilities.append("research")
    schema = _output_schema(config)
    has_inputs = bool(
        workspace and any(item.kind in {"input", "download"} for item in workspace.files.values())
    )
    manifest = _manifest(config)
    recommendation = None
    if manifest is not None:
        recommendation = recommend_initial_modality(
            manifest=manifest,
            required_capabilities=tuple(
                (config.get("configurable") or {}).get("required_capabilities") or ()
            ),
            has_workspace_inputs=has_inputs,
        )
        _emit(
            config,
            run_id=run_id,
            event_type=EventType.ROUTING_RECOMMENDED,
            status="recommended",
            modality=recommendation.recommended_modality.value,
            recommended_modality=recommendation.recommended_modality.value,
            route_reason=recommendation.reason,
        )
    _emit(
        config,
        run_id=run_id,
        event_type=EventType.NODE_COMPLETED,
        status="completed",
        node_id=INIT_NODE,
        provider=identity.provider,
        model_id=identity.model_id,
        workspace_id=workspace.mission_id if workspace else None,
    )
    return {
        "started_at": _now().isoformat(),
        "status": "initialized",
        "steps_executed": 0,
        "model_calls": 0,
        "tool_calls": 0,
        "tokens_used": 0,
        "tokens_usage_known": True,
        "recovery_counts": {},
        "last_fingerprint": None,
        "stall_count": 0,
        "continue_loop": True,
        "error": None,
        "proposal": None,
        "authorized": False,
        "unsupported": False,
        "provider_name": identity.provider,
        "model_id": identity.model_id,
        "workspace_id": workspace.mission_id if workspace else None,
        "authorized_capabilities": capabilities,
        "artifacts": [],
        "verification_evidence": [],
        "verification_status": VerificationStatus.UNVERIFIED.value,
        "workspace_write": _write_allowed(config),
        "execution_complete": False,
        "answer_generated": False,
        "workspace_has_inputs": has_inputs,
        "browser_enabled": ExecutionMode.BROWSER in _enabled_modalities(config),
        "visual_enabled": ExecutionMode.VISUAL in _enabled_modalities(config),
        "research_enabled": _research_enabled(config),
        "last_modality": None,
        "recommended_modality": (
            recommendation.recommended_modality.value if recommendation is not None else None
        ),
        "routing_recommendation": (
            recommendation.model_dump(mode="json") if recommendation is not None else None
        ),
        "routing_decision": None,
        "modality_transitions": [],
        "attempted_modality_transitions": [],
        "runtime_interventions": 0,
        "protocol_repairs": 0,
        "consecutive_invalid_responses": 0,
        "completion_authority": None,
        "finish_disposition": None,
        "observations": _initial_observations(config),
        "execution_strategy": _execution_strategy(config),
        "mission_plan": None,
        "active_subgoal_id": None,
        "proposed_subgoal_completion": [],
        "verified_subgoal_completion": [],
        "required_artifact_fields": list(schema.artifact_fields if schema is not None else []),
        "replan_count": 0,
        "plan_calls": 0,
        "action_fingerprints": [],
        "progress_recovery": _progress_recovery(config),
        "conversation_continuity": _conversation_continuity(config),
    }


def after_initialize(state: GraphState) -> Route:
    if state.get("error"):
        return "finalize"
    if state.get("execution_strategy") == "plan_execute" and not state.get("mission_plan"):
        return "plan"
    return "reason"


def plan(state: GraphState, config: RunnableConfig) -> GraphState:
    run_id = state["run_id"]
    try:
        remaining = ensure_deadline(float(state["deadline_monotonic"]))
        if int(state.get("model_calls", 0)) >= int(state["max_model_calls"]):
            raise BudgetExceededError("model-call budget exhausted")
        if int(state.get("steps_executed", 0)) >= int(state["max_steps"]):
            raise BudgetExceededError("step budget exhausted")
        replan_count = int(state.get("replan_count") or 0)
        if state.get("mission_plan") or int(state.get("plan_calls") or 0) > 0:
            if replan_count >= MAX_REPLANS:
                return _fail(
                    state,
                    "recovery_exhausted",
                    "replan budget exhausted",
                )
            replan_count += 1
        remaining_tokens = int(state["max_tokens"]) - int(state.get("tokens_used", 0))
        used_tokens = int(state.get("tokens_used", 0))
        usage_known = bool(state.get("tokens_usage_known", True))
        _emit(
            config,
            run_id=run_id,
            event_type=EventType.MODEL_STARTED,
            status="started",
            node_id=PLAN_NODE,
            provider=state.get("provider_name"),
            model_id=state.get("model_id"),
        )
        provider = _provider(config)
        timeout = bounded_timeout(remaining, float(state["deadline_monotonic"]))
        role: Literal["act", "plan", "replan"] = (
            "replan" if state.get("mission_plan") or replan_count else "plan"
        )
        completion = provider.complete(
            ModelRequest(
                run_id=run_id,
                objective=state["objective"],
                timeout_seconds=timeout,
                tool_ids=[],
                tools=[],
                max_output_tokens=min(1024, remaining_tokens),
                remaining_tokens=remaining_tokens,
                remaining_steps=max(
                    0, int(state["max_steps"]) - int(state.get("steps_executed", 0))
                ),
                remaining_tool_calls=max(
                    0, int(state["max_tool_calls"]) - int(state.get("tool_calls", 0))
                ),
                capabilities=_capability_payload(config),
                prompt_role=role,
                mission_plan=state.get("mission_plan")
                if isinstance(state.get("mission_plan"), dict)
                else None,
                last_error_class=state.get("last_error_class"),
                last_error_detail=state.get("last_error_detail"),
            )
        )
        used_tokens, usage_known = _accumulate_usage(state, completion)
        if usage_known and used_tokens > int(state["max_tokens"]):
            raise BudgetExceededError("token budget exhausted")
        _emit(
            config,
            run_id=run_id,
            event_type=EventType.MODEL_COMPLETED,
            status="completed",
            node_id=PLAN_NODE,
            provider=completion.provider,
            model_id=completion.model_id,
        )
        if completion.kind != "plan" or not completion.plan:
            raise InvalidModelResponseError("planner did not return a mission plan")
        parsed = parse_mission_plan(completion.plan)
        enabled = {item.value for item in _enabled_modalities(config)}
        if _research_enabled(config):
            enabled.add("research")
        validate_plan_capabilities(parsed, enabled)
        ready = ready_subgoal_ids(parsed, set())
        return {
            "mission_plan": parsed.model_dump(),
            "active_subgoal_id": ready[0] if ready else None,
            "verified_subgoal_completion": [],
            "proposed_subgoal_completion": [],
            "plan_calls": int(state.get("plan_calls") or 0) + 1,
            "replan_count": replan_count,
            "model_calls": int(state.get("model_calls", 0)) + 1,
            "steps_executed": int(state.get("steps_executed", 0)) + 1,
            "tokens_used": used_tokens,
            "tokens_usage_known": usage_known,
            "status": "planned",
            "continue_loop": True,
            "error": None,
            "last_error_class": None,
            "last_error_detail": None,
        }
    except ProviderError as exc:
        _emit(
            config,
            run_id=run_id,
            event_type=EventType.MODEL_FAILED,
            status="failed",
            node_id=PLAN_NODE,
            error_class=type(exc).__name__,
        )
        return {
            "plan_calls": int(state.get("plan_calls") or 0) + 1,
            "model_calls": int(state.get("model_calls", 0)) + 1,
            "steps_executed": int(state.get("steps_executed", 0)) + 1,
            "tokens_used": used_tokens,
            "tokens_usage_known": usage_known,
            "last_error_class": "invalid_plan",
            "last_error_detail": str(exc),
            "status": "invalid_plan",
            "continue_loop": True,
        }
    except InvalidModelResponseError as exc:
        _emit(
            config,
            run_id=run_id,
            event_type=EventType.MODEL_FAILED,
            status="failed",
            node_id=PLAN_NODE,
            error_class=type(exc).__name__,
        )
        return {
            "plan_calls": int(state.get("plan_calls") or 0) + 1,
            "replan_count": int(state.get("replan_count") or 0),
            "model_calls": int(state.get("model_calls", 0)) + 1,
            "steps_executed": int(state.get("steps_executed", 0)) + 1,
            "tokens_used": used_tokens,
            "tokens_usage_known": usage_known,
            "last_error_class": "invalid_plan",
            "last_error_detail": str(exc),
            "status": "invalid_plan",
            "continue_loop": True,
        }
    except BudgetExceededError as exc:
        return _fail(state, exc.code, str(exc))


def after_plan(state: GraphState) -> Route:
    if state.get("error"):
        return "finalize"
    if state.get("mission_plan"):
        return "reason"
    return "recover"


def _initial_observations(config: RunnableConfig) -> list[dict[str, Any]]:
    configurable = config.get("configurable") or {}
    collected: list[dict[str, Any]] = []
    for key in ("browser_initial_observation", "desktop_initial_observation"):
        initial = configurable.get(key)
        if isinstance(initial, dict) and initial.get("ok") is True:
            collected.append(initial)
    return collected


def _attempt_runtime_owned_completion(
    state: GraphState, config: RunnableConfig
) -> (
    tuple[TerminalStatus, VerificationStatus, str | None, dict[str, Any], list[dict[str, Any]], str]
    | None
):
    artifacts = list(state.get("artifacts") or [])
    workspace = _workspace(config)
    artifacts_ok: bool | None = None
    if artifacts:
        artifacts_ok = workspace is not None and verify_artifacts(workspace, artifacts)
    required = set((config.get("configurable") or {}).get("required_capabilities") or ())
    return try_runtime_owned_completion(
        observations=list(state.get("observations") or []),
        artifacts=artifacts,
        artifacts_ok=artifacts_ok,
        workspace=workspace,
        acceptance=_acceptance(config),
        grader_id=_grader_id(config),
        required_capabilities=required,
        required_artifact_fields=list(state.get("required_artifact_fields") or []),
        desktop_transfer_enabled=_desktop_transfer_enabled(config),
        workspace_write=_write_allowed(config),
        last_error_class=state.get("last_error_class"),
    )


def reason(state: GraphState, config: RunnableConfig) -> GraphState:
    run_id = state["run_id"]
    use_repair = (
        state.get("last_error_class") == "invalid_model_response"
        and int(state.get("protocol_repairs") or 0) < MAX_PROTOCOL_REPAIRS
    )
    try:
        remaining = ensure_deadline(float(state["deadline_monotonic"]))
        if int(state.get("model_calls", 0)) >= int(state["max_model_calls"]):
            raise BudgetExceededError("model-call budget exhausted")
        # shortcut: unknown provider usage is not treated as zero and cannot enforce a total.
        if bool(state.get("tokens_usage_known", True)) and int(state.get("tokens_used", 0)) >= int(
            state["max_tokens"]
        ):
            raise BudgetExceededError("token budget exhausted")
        if int(state.get("steps_executed", 0)) >= int(state["max_steps"]):
            raise BudgetExceededError("step budget exhausted")
        remaining_tokens = int(state["max_tokens"]) - int(state.get("tokens_used", 0))
        remaining_steps = int(state["max_steps"]) - int(state.get("steps_executed", 0))
        remaining_tools = int(state["max_tool_calls"]) - int(state.get("tool_calls", 0))
        full_visible = _visible_tools(state, config)
        reserve_active = _completion_reserve_active(state, remaining_tokens, remaining_steps)
        pending_final = (
            _pending_finalization_tools(full_visible, state, config) if reserve_active else []
        )
        visible = _phase_scoped_tools(
            full_visible,
            state,
            config,
            reserve_active=reserve_active,
            pending_finalization=pending_final,
        )
        if _last_turn(state):
            # Final turns: only finish remains, so the mission ends with an answer, not a timeout.
            visible = {}
        packed = pack_model_context(
            list(state.get("observations") or []),
            trajectory_pairs=_conversation_continuity(config),
        )
        compact = packed.observations
        plan_obj = _plan_from_state(state)
        active = _active_subgoal(state)
        ordered_ids = prioritize_tool_ids(sorted(visible), active)
        visible = {tool_id: visible[tool_id] for tool_id in ordered_ids if tool_id in visible}
        provider = _provider(config)
        protocol = _provider_protocol(provider)
        cards = tool_cards(visible, protocol=protocol.value)
        schema_tokens_est = _estimate_tool_schema_tokens(cards, protocol=protocol.value)
        _emit(
            config,
            run_id=run_id,
            event_type=EventType.CONTEXT_SELECTED,
            status="selected",
            node_id=REASON_NODE,
            context_item_count=len(compact) + int(packed.current_page is not None),
            tool_schema_tokens=schema_tokens_est,
            visible_tool_count=len(visible),
        )
        _emit(
            config,
            run_id=run_id,
            event_type=EventType.MODEL_STARTED,
            status="started",
            node_id=REASON_NODE,
            provider=state.get("provider_name"),
            model_id=state.get("model_id"),
            budget_name="tokens",
            budget_used=int(state.get("tokens_used", 0)),
            budget_limit=int(state["max_tokens"]),
            budget_usage_known=bool(state.get("tokens_usage_known", True)),
        )
        timeout = bounded_timeout(remaining, float(state["deadline_monotonic"]))
        working = None
        schema = _output_schema(config)
        required_fields = list(state.get("required_artifact_fields") or [])
        if _execution_strategy(config) == "plan_execute":
            working = mission_working_state(
                list(state.get("observations") or []),
                remaining_steps=remaining_steps,
                remaining_tool_calls=remaining_tools,
                current_page=packed.current_page,
                facts=packed.facts,
                plan=plan_obj,
                active_subgoal_id=state.get("active_subgoal_id"),
                proposed_complete=list(state.get("proposed_subgoal_completion") or []),
                verified_complete=list(state.get("verified_subgoal_completion") or []),
                artifacts=list(state.get("artifacts") or []),
                required_artifact_fields=required_fields,
                valid_refs=[],
            )
        elif _working_state_enabled(config):
            working = derive_working_state(
                list(state.get("observations") or []),
                remaining_steps=remaining_steps,
                remaining_tool_calls=remaining_tools,
                current_page=packed.current_page,
                recommended_modality=state.get("recommended_modality"),
                completion_reserve_active=reserve_active,
                pending_finalization=pending_final,
            )
        decision_started = time.monotonic()
        completion = provider.complete(
            ModelRequest(
                run_id=run_id,
                objective=state["objective"],
                timeout_seconds=timeout,
                tool_ids=list(visible),
                tools=cards,
                observations=compact,
                last_error_class=state.get("last_error_class"),
                last_error_detail=state.get("last_error_detail"),
                max_output_tokens=min(1024, remaining_tokens),
                remaining_tokens=remaining_tokens,
                remaining_steps=max(0, remaining_steps),
                remaining_tool_calls=max(0, remaining_tools),
                working_state=working,
                output_schema=None if schema is None else schema.model_dump(),
                capabilities=_capability_payload(config),
                current_page=packed.current_page,
                retained_facts=packed.facts,
                prompt_role="repair" if use_repair else "act",
                mission_plan=plan_obj.model_dump() if plan_obj is not None else None,
                active_subgoal=(
                    {
                        "id": active.id,
                        "description": active.description,
                        "expected_evidence": active.expected_evidence,
                        "completion_condition": active.completion_condition,
                    }
                    if active is not None
                    else None
                ),
            )
        )
        ensure_deadline(float(state["deadline_monotonic"]))
        used_tokens, usage_known = _accumulate_usage(state, completion)
        if usage_known and used_tokens > int(state["max_tokens"]):
            raise BudgetExceededError("token budget exhausted")
        proposal = completion.model_dump()
        model_usage = list(state.get("model_usage") or [])
        model_usage.append(
            {
                "call": int(state.get("model_calls", 0)) + 1,
                "kind": completion.kind,
                "prompt_tokens": completion.prompt_tokens,
                "completion_tokens": completion.completion_tokens,
                "usage_known": completion.usage_known,
                "tool_schema_tokens": schema_tokens_est,
                "visible_tool_count": len(visible),
                "latency_ms": round((time.monotonic() - decision_started) * 1000),
            }
        )
        _emit(
            config,
            run_id=run_id,
            event_type=EventType.MODEL_COMPLETED,
            status="completed",
            node_id=REASON_NODE,
            provider=completion.provider,
            model_id=completion.model_id,
            budget_usage_known=usage_known,
        )
        _emit(
            config,
            run_id=run_id,
            event_type=EventType.BUDGET,
            status="consumed",
            budget_name="tokens",
            budget_used=used_tokens,
            budget_limit=int(state["max_tokens"]),
            budget_usage_known=usage_known,
        )
        if completion.kind == "finish" and _should_defer_finish(state, proposal, config):
            unused = _unused_content_tools(state, config)
            claimed_unavailable = bool(
                completion.unsupported
                or completion.disposition == FinishDisposition.CAPABILITY_UNAVAILABLE.value
            )
            code = (
                "false_unavailable"
                if (unused and claimed_unavailable)
                or (state.get("browser_enabled") and claimed_unavailable)
                else "missing_evidence"
            )
            _emit(
                config,
                run_id=run_id,
                event_type=EventType.RECOVERY,
                status="attempted",
                recovery_attempt=1,
                error_class=code,
                failure_class=code,
            )
            return {
                "proposal": {"kind": "invalid"},
                "model_calls": int(state.get("model_calls", 0)) + 1,
                "steps_executed": int(state.get("steps_executed", 0)) + 1,
                "tokens_used": used_tokens,
                "tokens_usage_known": usage_known,
                "model_usage": model_usage,
                "last_error_class": code,
                "last_error_detail": _finish_defer_detail(code, state, config),
                "status": code,
                "continue_loop": True,
                "authorized": False,
                "error": None,
            }
        if completion.kind == "tool":
            _emit(
                config,
                run_id=run_id,
                event_type=EventType.TOOL_PROPOSED,
                status="proposed",
                tool_id=_trace_tool_id(str(completion.tool_id or "")),
            )
        repairs = int(state.get("protocol_repairs") or 0)
        if use_repair:
            repairs += 1
            _emit(
                config,
                run_id=run_id,
                event_type=EventType.RECOVERY,
                status="repaired",
                recovery_attempt=repairs,
                error_class="invalid_model_response",
                failure_class="protocol_repair",
            )
        return {
            "proposal": proposal,
            "model_calls": int(state.get("model_calls", 0)) + 1,
            "steps_executed": int(state.get("steps_executed", 0)) + 1,
            "tokens_used": used_tokens,
            "tokens_usage_known": usage_known,
            "model_usage": model_usage,
            "protocol_repairs": repairs,
            "consecutive_invalid_responses": 0,
            "last_error_class": None if use_repair else state.get("last_error_class"),
            "last_error_detail": None if use_repair else state.get("last_error_detail"),
            "authorized": False,
            "status": "reasoned",
            "continue_loop": True,
            "error": None,
        }
    except InvalidModelResponseError as exc:
        _emit(
            config,
            run_id=run_id,
            event_type=EventType.MODEL_FAILED,
            status="failed",
            node_id=REASON_NODE,
            error_class=type(exc).__name__,
        )
        if _attempt_runtime_owned_completion(state, config) is not None:
            return {
                "proposal": {"kind": "runtime_complete"},
                "model_calls": int(state.get("model_calls", 0)) + 1,
                "steps_executed": int(state.get("steps_executed", 0)) + 1,
                "authorized": False,
                "status": "runtime_complete_pending",
                "continue_loop": True,
                "error": None,
            }
        excerpt = getattr(exc, "raw_excerpt", None)
        detail = f"{exc}; do not repeat completed mutating actions; return valid finish or tool"
        if isinstance(excerpt, str) and excerpt:
            detail += f" (previous plain-text reply excerpt: {excerpt!r})"
        repairs = int(state.get("protocol_repairs") or 0) + (1 if use_repair else 0)
        consec = int(state.get("consecutive_invalid_responses") or 0) + 1
        return {
            "proposal": {"kind": "invalid"},
            "model_calls": int(state.get("model_calls", 0)) + 1,
            "steps_executed": int(state.get("steps_executed", 0)) + 1,
            "protocol_repairs": repairs,
            "consecutive_invalid_responses": consec,
            "last_error_class": exc.code,
            "last_error_detail": detail,
            "status": "invalid_model_response",
            "continue_loop": True,
        }
    except ProviderError as exc:
        _emit(
            config,
            run_id=run_id,
            event_type=EventType.MODEL_FAILED,
            status="failed",
            node_id=REASON_NODE,
            error_class=type(exc).__name__,
        )
        return {
            "proposal": {"kind": "invalid"},
            "model_calls": int(state.get("model_calls", 0)) + 1,
            "steps_executed": int(state.get("steps_executed", 0)) + 1,
            "last_error_class": exc.code,
            "status": "provider_error",
            "continue_loop": True,
        }
    except BudgetExceededError as exc:
        return _fail(state, exc.code, str(exc))


def after_reason(state: GraphState) -> Route:
    if state.get("error"):
        return "finalize"
    kind = (state.get("proposal") or {}).get("kind")
    if kind in {"finish", "runtime_complete"}:
        return "verify"
    if kind == "tool":
        return "authorize"
    return "recover"


def authorize(state: GraphState, config: RunnableConfig) -> GraphState:
    run_id = state["run_id"]
    proposal = state.get("proposal") or {}
    tool_id = str(proposal.get("tool_id") or "")
    raw_args = proposal.get("arguments")
    arguments: dict[str, Any] = raw_args if isinstance(raw_args, dict) else {}
    registry = get_registry()
    spec = registry.get(tool_id)
    if spec is None:
        _emit(
            config,
            run_id=run_id,
            event_type=EventType.AUTH_DECISION,
            status="denied",
            tool_id="unregistered_tool",
            decision="deny",
            error_class="unknown_tool",
        )
        return {
            "authorized": False,
            "last_error_class": "unknown_tool",
            "last_error_detail": (
                f"unknown tool {tool_id!r}; valid tools: {', '.join(sorted(registry))}"
            ),
            "status": "unauthorized",
            "continue_loop": True,
        }
    requested = spec.permission
    requested_raw = proposal.get("permission")
    if isinstance(requested_raw, str):
        try:
            requested = PermissionClass(requested_raw)
        except ValueError:
            requested = PermissionClass.EXTERNAL_SIDE_EFFECT
    action_id = f"act-{int(state.get('tool_calls', 0)) + 1:04d}"
    action = ActionRequest(
        action_id=action_id,
        modality=spec.modality,
        tool_id=spec.tool_id,
        arguments=arguments,
        permission=requested,
    )
    try:
        authorize_action(
            action,
            _policy(config),
            registry=registry,
            workspace_write=_write_allowed(config),
            enabled_modalities=_enabled_modalities(config),
            research_enabled=_research_enabled(config),
            desktop_interaction_enabled=ExecutionMode.VISUAL in _enabled_modalities(config),
            desktop_transfer_enabled=_desktop_transfer_enabled(config),
        )
        manifest = _manifest(config)
        if manifest is None:
            raise UnsupportedExecutionError(
                "capability manifest missing", code="capability_unavailable"
            )
        previous_raw = state.get("last_modality")
        previous = ExecutionMode(previous_raw) if previous_raw else None
        dependencies = tuple(
            str(item.get("action_id"))
            for item in (state.get("observations") or [])[-3:]
            if item.get("ok") is True and item.get("action_id")
        )
        recommended_raw = state.get("recommended_modality")
        recommended = ExecutionMode(recommended_raw) if recommended_raw else None
        decision = decide_route(
            spec,
            manifest=manifest,
            required_capabilities=tuple(
                (config.get("configurable") or {}).get("required_capabilities") or ()
            ),
            previous_modality=previous,
            transitions=tuple(
                ExecutionMode(item) for item in state.get("modality_transitions") or []
            ),
            remaining_tool_calls=int(state["max_tool_calls"]) - int(state.get("tool_calls", 0)),
            evidence_dependencies=dependencies,
            session_started=(
                spec.modality is ExecutionMode.PROGRAMMATIC
                or (
                    _workspace(config) is not None
                    and getattr(
                        _workspace(config),
                        "browser_session"
                        if spec.modality is ExecutionMode.BROWSER
                        else "desktop_session",
                        None,
                    )
                    is not None
                )
            ),
            recommended_modality=recommended,
            attempted_transitions=tuple(
                ExecutionMode(item) for item in state.get("attempted_modality_transitions") or []
            ),
            last_error_class=state.get("last_error_class"),
        )
    except (AuthorizationError, UnsupportedExecutionError) as exc:
        _emit(
            config,
            run_id=run_id,
            event_type=EventType.AUTH_DECISION,
            status="denied",
            tool_id=spec.tool_id,
            action_id=action_id,
            decision="deny",
            error_class=type(exc).__name__,
        )
        return {
            "authorized": False,
            "last_error_class": exc.code,
            "last_error_detail": str(exc),
            "status": "unauthorized",
            "continue_loop": True,
        }
    fingerprint = _fingerprint(spec.tool_id, arguments)
    if fingerprint == state.get("last_fingerprint"):
        return {
            "authorized": False,
            "last_error_class": "stalled_actions",
            "last_error_detail": (
                "repeated the same tool and arguments; change arguments or finish"
            ),
            "stall_count": int(state.get("stall_count", 0)) + 1,
            "status": "stalled",
            "continue_loop": True,
        }
    _emit(
        config,
        run_id=run_id,
        event_type=EventType.AUTH_DECISION,
        status="authorized",
        tool_id=spec.tool_id,
        action_id=action_id,
        decision="allow",
        modality=spec.modality.value,
        route_reason=decision.reason_code.value,
    )
    return {
        "authorized": True,
        "routing_decision": decision.model_dump(mode="json"),
        "last_fingerprint": fingerprint,
        "stall_count": 0,
        "status": "authorized",
        "continue_loop": True,
    }


def after_authorize(state: GraphState) -> Route:
    if state.get("error"):
        return "finalize"
    if state.get("authorized"):
        return "execute"
    return "recover"


def execute(state: GraphState, config: RunnableConfig) -> GraphState:
    run_id = state["run_id"]
    try:
        remaining = ensure_deadline(float(state["deadline_monotonic"]))
        if int(state.get("tool_calls", 0)) >= int(state["max_tool_calls"]):
            raise BudgetExceededError("tool-call budget exhausted")
        proposal = state.get("proposal") or {}
        tool_id = str(proposal.get("tool_id") or "")
        raw_args = proposal.get("arguments")
        arguments: dict[str, Any] = raw_args if isinstance(raw_args, dict) else {}
        spec = get_registry()[tool_id]
        action_id = f"act-{int(state.get('tool_calls', 0)) + 1:04d}"
        _emit(
            config,
            run_id=run_id,
            event_type=EventType.TOOL_STARTED,
            status="started",
            tool_id=tool_id,
            action_id=action_id,
            modality=spec.modality.value,
        )
        _start_lazy_session(spec.modality, config, deadline=float(state["deadline_monotonic"]))
        remaining = ensure_deadline(float(state["deadline_monotonic"]))
        timeout = bounded_timeout(spec.timeout_seconds, float(state["deadline_monotonic"]))
        workspace = _workspace(config)
        session = _browser(config) or getattr(workspace, "browser_session", None)
        desktop = _desktop(config) or getattr(workspace, "desktop_session", None)
        previous = state.get("last_modality")
        transitions = list(state.get("modality_transitions") or [])
        attempted_transitions = list(state.get("attempted_modality_transitions") or [])
        is_transition = bool(previous and previous != spec.modality.value)
        route = state.get("routing_decision") or {}
        route_reason = str(route.get("reason_code") or "model_preferred_tool")
        if is_transition:
            attempted_transitions.append(spec.modality.value)
            _emit(
                config,
                run_id=run_id,
                event_type=EventType.MODALITY,
                status="attempted",
                modality=spec.modality.value,
                tool_id=tool_id,
                route_reason=route_reason,
                recommended_modality=state.get("recommended_modality"),
            )
        tool_started_t = time.monotonic()
        output = execute_tool(
            spec,
            arguments,
            timeout_seconds=min(timeout, remaining),
            context=ToolContext(
                workspace,
                write_allowed=_write_allowed(config),
                browser=session,
                research=_research_budget(config),
                desktop=desktop,
            ),
        )
        if is_transition:
            transitions.append(spec.modality.value)
            _emit(
                config,
                run_id=run_id,
                event_type=EventType.MODALITY,
                status="transitioned",
                modality=spec.modality.value,
                tool_id=tool_id,
                route_reason=route_reason,
                recommended_modality=state.get("recommended_modality"),
            )
        _emit(
            config,
            run_id=run_id,
            event_type=EventType.TOOL_COMPLETED,
            status="completed",
            tool_id=tool_id,
            action_id=action_id,
            duration_ms=round((time.monotonic() - tool_started_t) * 1000, 3),
            modality=spec.modality.value,
        )
        observation = {
            "tool_id": tool_id,
            "ok": True,
            "output": output,
            "action_id": action_id,
            "arguments": arguments,
        }
        artifacts = list(state.get("artifacts") or [])
        if tool_id in {"artifact_write", "desktop_export_file"}:
            artifacts.append(
                {
                    "artifact_id": output.get("artifact_id"),
                    "relative_path": output.get("relative_path"),
                    "content_type": output.get("content_type"),
                    "size_bytes": output.get("size_bytes"),
                    "sha256": output.get("sha256"),
                }
            )
            _emit(
                config,
                run_id=run_id,
                event_type=EventType.ARTIFACT_CREATED,
                status="created",
                artifact_id=str(output.get("artifact_id")),
            )
        return {
            "last_observation": observation,
            "tool_calls": int(state.get("tool_calls", 0)) + 1,
            "artifacts": artifacts,
            "status": "executed",
            "continue_loop": True,
            "error": None,
            "last_modality": spec.modality.value,
            "modality_transitions": transitions,
            "attempted_modality_transitions": attempted_transitions,
        }
    except ToolError as exc:
        tool_id = str((state.get("proposal") or {}).get("tool_id") or "")
        spec_failed = get_registry().get(tool_id)
        previous_failed = state.get("last_modality")
        attempted_failed = list(state.get("attempted_modality_transitions") or [])
        if (
            spec_failed is not None
            and previous_failed
            and previous_failed != spec_failed.modality.value
        ):
            attempted_failed.append(spec_failed.modality.value)
            route_failed = state.get("routing_decision") or {}
            _emit(
                config,
                run_id=run_id,
                event_type=EventType.MODALITY,
                status="failed",
                modality=spec_failed.modality.value,
                tool_id=_trace_tool_id(tool_id),
                route_reason=str(route_failed.get("reason_code") or "model_preferred_tool"),
                error_class=exc.code,
                recommended_modality=state.get("recommended_modality"),
            )
        _emit(
            config,
            run_id=run_id,
            event_type=EventType.TOOL_FAILED,
            status="failed",
            tool_id=_trace_tool_id(tool_id) if tool_id else None,
            error_class=exc.code,
        )
        raw_args = (state.get("proposal") or {}).get("arguments")
        failed_args: dict[str, Any] = raw_args if isinstance(raw_args, dict) else {}
        return {
            "last_observation": {
                "tool_id": tool_id,
                "ok": False,
                "error_class": exc.code,
                "error": str(exc),
                "arguments": failed_args,
            },
            "tool_calls": int(state.get("tool_calls", 0)) + 1,
            "last_error_class": exc.code,
            "last_error_detail": str(exc),
            "status": "tool_failed",
            "continue_loop": True,
            "attempted_modality_transitions": attempted_failed,
        }
    except BudgetExceededError as exc:
        return _fail(state, exc.code, str(exc))


def observe(state: GraphState, config: RunnableConfig) -> GraphState:
    run_id = state["run_id"]
    observation = state.get("last_observation") or {}
    history = list(state.get("observations") or [])
    if observation:
        history.append(observation)
    _emit(
        config,
        run_id=run_id,
        event_type=EventType.NODE_COMPLETED,
        status="completed",
        node_id=OBSERVE_NODE,
        tool_id=_trace_tool_id(str(observation.get("tool_id")))
        if observation.get("tool_id")
        else None,
    )
    failed = observation.get("ok") is False
    artifacts = list(state.get("artifacts") or [])
    updates = _sync_subgoals(state, history, artifacts)
    stall = None
    if _progress_recovery(config) and not failed:
        stall = detect_no_progress(
            history,
            artifacts=artifacts,
            required_artifact=bool(state.get("required_artifact_fields")),
            last_error_class=state.get("last_error_class"),
        )
    payload: GraphState = {
        "observations": history,
        "status": "no_progress" if stall else "observed",
        "continue_loop": True,
        "last_error_class": stall
        if stall
        else (str(observation.get("error_class")) if failed else None),
        "last_error_detail": (
            "no new evidence from recent actions"
            if stall
            else (str(observation.get("error")) if failed else None)
        ),
        "execution_complete": True,
    }
    if "verified_subgoal_completion" in updates:
        payload["verified_subgoal_completion"] = updates["verified_subgoal_completion"]
    if "active_subgoal_id" in updates:
        payload["active_subgoal_id"] = updates["active_subgoal_id"]
    return payload


def after_observe(state: GraphState) -> Route:
    observation = state.get("last_observation") or {}
    if observation.get("ok") is False or state.get("last_error_class") == "no_progress":
        return "recover"
    return "verify"


def _complete_runtime_owned_state(
    state: GraphState,
    config: RunnableConfig,
    verified: tuple[
        TerminalStatus, VerificationStatus, str | None, dict[str, Any], list[dict[str, Any]], str
    ],
) -> GraphState:
    run_id = state["run_id"]
    status, vstatus, _code, output, evidence, answer = verified
    artifacts = list(state.get("artifacts") or [])
    if artifacts:
        _emit(
            config,
            run_id=run_id,
            event_type=EventType.ARTIFACT_VERIFIED,
            status="verified",
        )
    _emit(
        config,
        run_id=run_id,
        event_type=EventType.VERIFY,
        status=vstatus.value,
        verify_outcome="runtime_owned_verified",
        verification_status=vstatus.value,
    )
    return {
        "verify_outcome": "runtime_owned_verified",
        "verification_status": vstatus.value,
        "verification_evidence": evidence,
        "finish_answer": answer,
        "unsupported": False,
        "continue_loop": False,
        "status": status.value,
        "output": output,
        "error": None,
        "answer_generated": True,
        "execution_complete": True,
        "evidence_grounded": True,
        "artifact_integrity": _evidence_value(evidence, "artifact_integrity"),
        "objective_correct": True,
        "finish_disposition": output.get("disposition"),
        "completion_authority": "runtime_owned",
    }


def verify(state: GraphState, config: RunnableConfig) -> GraphState:
    run_id = state["run_id"]
    proposal = state.get("proposal") or {}
    if proposal.get("kind") == "runtime_complete":
        verified = _attempt_runtime_owned_completion(state, config)
        if verified is not None:
            return _complete_runtime_owned_state(state, config, verified)
        return {
            "verify_outcome": "recover",
            "continue_loop": True,
            "status": "invalid_model_response",
            "last_error_class": "invalid_model_response",
            "last_error_detail": (
                "runtime completion preconditions not satisfied; return a valid tool or finish call"
            ),
            "proposal": {"kind": "invalid"},
            "authorized": False,
        }
    if proposal.get("kind") == "finish":
        unsupported = bool(proposal.get("unsupported"))
        disposition = proposal.get("disposition")
        answer = proposal.get("answer")
        schema = _output_schema(config)
        format_ok = True
        format_corrected = False
        raw_answer = answer if isinstance(answer, str) else None
        if isinstance(answer, str) and schema is not None:
            serialized, format_ok, format_corrected = apply_output_contract(answer, schema)
            answer = serialized
        artifacts = list(state.get("artifacts") or [])
        workspace = _workspace(config)
        artifacts_ok: bool | None = None
        if artifacts:
            artifacts_ok = workspace is not None and verify_artifacts(workspace, artifacts)
            _emit(
                config,
                run_id=run_id,
                event_type=EventType.ARTIFACT_VERIFIED,
                status="verified" if artifacts_ok else "failed",
            )
        required = set((config.get("configurable") or {}).get("required_capabilities") or ())
        interventions = int(state.get("runtime_interventions") or 0)
        if _runtime_evaluator_enabled(config) and interventions < MAX_RUNTIME_INTERVENTIONS:
            discrepancy = evaluate_runtime_finish(
                disposition=disposition if isinstance(disposition, str) else None,
                unsupported=unsupported,
                observations=list(state.get("observations") or []),
                artifacts=artifacts,
                workspace=workspace,
                required_capabilities=required,
                required_artifact_fields=list(state.get("required_artifact_fields") or []),
                desktop_transfer_enabled=_desktop_transfer_enabled(config),
                workspace_write=_write_allowed(config),
            )
            if discrepancy is not None:
                disc_code, disc_msg = discrepancy
                _emit(
                    config,
                    run_id=run_id,
                    event_type=EventType.RUNTIME_INTERVENTION,
                    status="intervened",
                    node_id=VERIFY_NODE,
                    error_class="runtime_eval_discrepancy",
                    failure_class=disc_code,
                    recovery_attempt=interventions + 1,
                )
                return {
                    "verify_outcome": "recover",
                    "continue_loop": True,
                    "status": "runtime_intervention",
                    "runtime_interventions": interventions + 1,
                    "last_error_class": "runtime_eval_discrepancy",
                    "last_error_detail": disc_msg,
                    "proposal": {"kind": "invalid"},
                    "authorized": False,
                }
        status, vstatus, code, output, evidence = verify_finish(
            answer=answer if isinstance(answer, str) else None,
            unsupported=unsupported,
            observations=list(state.get("observations") or []),
            artifacts=artifacts,
            artifacts_ok=artifacts_ok,
            acceptance=_acceptance(config),
            grader_id=_grader_id(config),
            disposition=disposition if isinstance(disposition, str) else None,
            require_browser_evidence="browser" in required,
            require_research_evidence="research" in required,
            workspace=_workspace(config),
        )
        _emit(
            config,
            run_id=run_id,
            event_type=EventType.VERIFY,
            status=vstatus.value,
            verify_outcome=vstatus.value,
            verification_status=vstatus.value,
        )
        error = None
        if code is not None:
            error = {"code": code, "message": str(output.get("message") or code)}
        if status is TerminalStatus.COMPLETED and vstatus is VerificationStatus.UNVERIFIABLE:
            error = {
                "code": "unverifiable",
                "message": "objective cannot be deterministically verified",
            }
        if schema is not None:
            output["format_ok"] = format_ok
            output["format_corrected"] = format_corrected
            if format_corrected:
                output["raw_answer"] = raw_answer
        output["completion_authority"] = "model_proposed"
        return {
            "verify_outcome": vstatus.value,
            "verification_status": vstatus.value,
            "verification_evidence": evidence,
            "finish_answer": answer if isinstance(answer, str) else None,
            "unsupported": unsupported,
            "continue_loop": False,
            "status": status.value,
            "output": output,
            "error": error,
            "answer_generated": isinstance(answer, str) and bool(str(answer).strip()),
            "execution_complete": True,
            "evidence_grounded": bool(_evidence_value(evidence, "evidence_grounded")),
            "artifact_integrity": _evidence_value(evidence, "artifact_integrity"),
            "objective_correct": _evidence_value(evidence, "objective_correct"),
            "finish_disposition": output.get("disposition"),
            "completion_authority": "model_proposed",
        }
    if int(state.get("steps_executed", 0)) >= int(state["max_steps"]):
        verified = _attempt_runtime_owned_completion(state, config)
        if verified is not None:
            return _complete_runtime_owned_state(state, config, verified)
        return _fail(state, "budget_exceeded", "step budget exhausted")
    _emit(
        config,
        run_id=run_id,
        event_type=EventType.VERIFY,
        status="continue",
        verify_outcome="continue",
    )
    return {"verify_outcome": "continue", "continue_loop": True, "status": "continue"}


def after_verify(state: GraphState) -> Route:
    if not state.get("continue_loop"):
        return "finalize"
    if state.get("verify_outcome") == "recover":
        return "recover"
    if _should_replan(state):
        return "plan"
    return "reason"


def recover(state: GraphState, config: RunnableConfig) -> GraphState:
    run_id = state["run_id"]
    code = str(state.get("last_error_class") or "recoverable_failure")
    counts = dict(state.get("recovery_counts") or {})
    attempt = int(counts.get(code, 0)) + 1
    counts[code] = attempt
    _emit(
        config,
        run_id=run_id,
        event_type=EventType.RECOVERY,
        status="attempted",
        recovery_attempt=attempt,
        error_class=canonical_error_class(code),
        failure_class=canonical_error_class(code),
    )
    limit = BROWSER_RECOVERY_ATTEMPTS if code in _BROWSER_RECOVERY else MAX_RECOVERY_ATTEMPTS
    if code == "invalid_model_response":
        consec = int(state.get("consecutive_invalid_responses") or 0)
        if consec <= MAX_RECOVERY_ATTEMPTS and attempt <= MAX_PROTOCOL_REPAIRS:
            limit = MAX_PROTOCOL_REPAIRS
        else:
            limit = 0
    if code == "invalid_plan" and attempt > limit:
        # Planning is optional; execute with the existing ReAct path.
        return {
            "recovery_counts": counts,
            "continue_loop": True,
            "status": "recovering",
            "authorized": False,
            "last_error_class": None,
            "last_error_detail": None,
        }
    if attempt > limit:
        return {
            "recovery_counts": counts,
            "continue_loop": False,
            "status": TerminalStatus.FAILED.value,
            "error": {
                "code": "recovery_exhausted",
                "message": f"recovery exhausted for {code}",
            },
        }
    return {
        "recovery_counts": counts,
        "continue_loop": True,
        "status": "recovering",
        "authorized": False,
    }


def after_recover(state: GraphState) -> Route:
    if not state.get("continue_loop"):
        return "finalize"
    if _should_replan(state):
        return "plan"
    return "reason"


def finalize(state: GraphState, config: RunnableConfig) -> GraphState:
    run_id = state["run_id"]
    completed = _now()
    status = str(state.get("status") or TerminalStatus.FAILED.value)
    if status not in {item.value for item in TerminalStatus}:
        status = TerminalStatus.FAILED.value if state.get("error") else TerminalStatus.BLOCKED.value
    _emit(
        config,
        run_id=run_id,
        event_type=EventType.NODE_COMPLETED,
        status="completed",
        node_id=FINALIZE_NODE,
        verification_status=state.get("verification_status"),
    )
    return {"completed_at": completed.isoformat(), "status": status, "continue_loop": False}


def build_agent_graph() -> StateGraph[GraphState]:
    graph: StateGraph[GraphState] = StateGraph(GraphState)
    graph.add_node(INIT_NODE, initialize)
    graph.add_node(PLAN_NODE, plan)
    graph.add_node(REASON_NODE, reason)
    graph.add_node(AUTHORIZE_NODE, authorize)
    graph.add_node(EXECUTE_NODE, execute)
    graph.add_node(OBSERVE_NODE, observe)
    graph.add_node(VERIFY_NODE, verify)
    graph.add_node(RECOVER_NODE, recover)
    graph.add_node(FINALIZE_NODE, finalize)
    graph.add_edge(START, INIT_NODE)
    graph.add_conditional_edges(
        INIT_NODE,
        after_initialize,
        {"plan": PLAN_NODE, "reason": REASON_NODE, "finalize": FINALIZE_NODE},
    )
    graph.add_conditional_edges(
        PLAN_NODE,
        after_plan,
        {"reason": REASON_NODE, "recover": RECOVER_NODE, "finalize": FINALIZE_NODE},
    )
    graph.add_conditional_edges(
        REASON_NODE,
        after_reason,
        {
            "authorize": AUTHORIZE_NODE,
            "verify": VERIFY_NODE,
            "recover": RECOVER_NODE,
            "finalize": FINALIZE_NODE,
        },
    )
    graph.add_conditional_edges(
        AUTHORIZE_NODE,
        after_authorize,
        {"execute": EXECUTE_NODE, "recover": RECOVER_NODE, "finalize": FINALIZE_NODE},
    )
    graph.add_edge(EXECUTE_NODE, OBSERVE_NODE)
    graph.add_conditional_edges(
        OBSERVE_NODE,
        after_observe,
        {"verify": VERIFY_NODE, "recover": RECOVER_NODE},
    )
    graph.add_conditional_edges(
        VERIFY_NODE,
        after_verify,
        {
            "plan": PLAN_NODE,
            "reason": REASON_NODE,
            "recover": RECOVER_NODE,
            "finalize": FINALIZE_NODE,
        },
    )
    graph.add_conditional_edges(
        RECOVER_NODE,
        after_recover,
        {"plan": PLAN_NODE, "reason": REASON_NODE, "finalize": FINALIZE_NODE},
    )
    graph.add_edge(FINALIZE_NODE, END)
    return graph


def compile_agent_graph() -> CompiledStateGraph[GraphState]:
    return build_agent_graph().compile()


def _result_from_state(state: GraphState, request: MissionRequest) -> MissionResult:
    started = datetime.fromisoformat(state["started_at"])
    completed_raw = state.get("completed_at")
    completed = datetime.fromisoformat(completed_raw) if completed_raw else _now()
    raw_status = state.get("status", TerminalStatus.FAILED.value)
    try:
        status = TerminalStatus(raw_status)
    except ValueError:
        status = TerminalStatus.FAILED
    error_payload = state.get("error")
    error = MissionError.model_validate(error_payload) if error_payload else None
    output = dict(state.get("output") or {})
    if not output.get("evidence_refs"):
        output["evidence_refs"] = [
            {
                "tool_id": item.get("tool_id"),
                "action_id": item.get("action_id"),
                "ok": item.get("ok"),
            }
            for item in (state.get("observations") or [])
            if item.get("tool_id")
        ]
    raw_verify = state.get("verification_status") or VerificationStatus.UNVERIFIED.value
    try:
        verification = VerificationStatus(raw_verify)
    except ValueError:
        verification = VerificationStatus.UNVERIFIED
    artifacts = []
    for item in state.get("artifacts") or []:
        try:
            artifacts.append(ArtifactRef.model_validate(item))
        except Exception:
            continue
    return MissionResult(
        run_id=request.require_run_id(),
        status=status,
        output=output,
        error=error,
        steps_executed=int(state.get("steps_executed", 0)),
        started_at=started,
        completed_at=completed,
        duration_ms=max(0.0, (completed - started).total_seconds() * 1000),
        dry_run=request.dry_run,
        verification_status=verification,
        artifacts=artifacts,
        workspace_id=state.get("workspace_id"),
        execution_complete=bool(state.get("execution_complete")),
        answer_generated=bool(state.get("answer_generated")),
        evidence_grounded=bool(state.get("evidence_grounded")),
        artifact_integrity=state.get("artifact_integrity"),
        objective_correct=state.get("objective_correct"),
        finish_disposition=(
            FinishDisposition(str(state.get("finish_disposition")))
            if state.get("finish_disposition") in {item.value for item in FinishDisposition}
            else None
        ),
    )


def run_agent_mission(
    request: MissionRequest,
    sink: TraceSink,
    *,
    provider: ModelProvider,
    policy: ExecutionPolicy | None = None,
    data_dir: Path | None = None,
    workspace_limits: WorkspaceLimits | None = None,
) -> MissionResult:
    apply_external_telemetry_restrictions()
    run_id = request.require_run_id()
    started_at = _now()
    deadline = deadline_monotonic(request.timeout_seconds)
    sink.emit(TraceEvent(run_id=run_id, event_type=EventType.MISSION_STARTED, status="started"))
    sink.emit(TraceEvent(run_id=run_id, event_type=EventType.MISSION_VALIDATED, status="validated"))
    resolved_policy = policy or load_policy()
    try:
        required_at_intake = None
        if request.adaptive_routing:
            required_at_intake = set(request.required_capabilities)
            if request.execution_mode is not None:
                required_at_intake.add(request.execution_mode.value)
            if request.visual_only:
                required_at_intake.add("visual")
        probe_required = (
            required_at_intake
            if required_at_intake is not None
            else {
                name
                for name, requested in (
                    ("browser", request.browser_requested()),
                    ("visual", request.visual_requested()),
                    ("research", request.research_requested()),
                )
                if requested
            }
        )
        if "browser" in probe_required and (
            not resolved_policy.allow_browser
            or ExecutionMode.BROWSER not in resolved_policy.supported_modalities
        ):
            raise UnsupportedExecutionError(
                "browser execution is not authorized by policy", code="browser_not_authorized"
            )
        if "visual" in probe_required and (
            not resolved_policy.allow_visual
            or ExecutionMode.VISUAL not in resolved_policy.supported_modalities
        ):
            raise UnsupportedExecutionError(
                "visual execution is not authorized by policy", code="visual_not_authorized"
            )
        if "research" in probe_required and not resolved_policy.allow_research:
            raise UnsupportedExecutionError(
                "research is not authorized by policy", code="research_not_authorized"
            )
        manifest = build_manifest(request, resolved_policy)
        enforce_requested_capabilities(manifest, required_capabilities=required_at_intake)
    except UnsupportedExecutionError as exc:
        now = _now()
        sink.emit(
            TraceEvent(
                run_id=run_id,
                event_type=EventType.MISSION_FAILED,
                status="blocked",
                error_class=type(exc).__name__,
            )
        )
        return MissionResult(
            run_id=run_id,
            status=TerminalStatus.BLOCKED,
            output={"disposition": FinishDisposition.CAPABILITY_UNAVAILABLE.value},
            error=MissionError(code=exc.code, message=str(exc)),
            steps_executed=0,
            started_at=started_at,
            completed_at=now,
            duration_ms=max(0.0, (now - started_at).total_seconds() * 1000),
            dry_run=False,
            verification_status=VerificationStatus.UNSUPPORTED,
            finish_disposition=FinishDisposition.CAPABILITY_UNAVAILABLE,
        )
    workspace: Workspace | None = None
    browser = None
    desktop = None
    browser_initial: dict[str, Any] | None = None
    desktop_initial: dict[str, Any] | None = None
    from virtual_insanity.config import load_settings

    settings = load_settings()
    root = data_dir if data_dir is not None else settings.resolved_data_dir()
    limits = workspace_limits or WorkspaceLimits(**settings.workspace_limits())
    lazy_sessions = os.environ.get("VI_LAZY_SESSIONS", "0").lower() in {"1", "true", "yes"}
    lazy_browser = (
        lazy_sessions
        and request.adaptive_routing
        and "browser" not in request.required_capabilities
        and request.execution_mode is not ExecutionMode.BROWSER
    )
    lazy_visual = (
        lazy_sessions
        and request.adaptive_routing
        and "visual" not in request.required_capabilities
        and request.execution_mode is not ExecutionMode.VISUAL
        and not request.visual_only
    )

    def cleanup_startup() -> None:
        try:
            if browser is not None:
                browser.close()
                sink.emit(
                    TraceEvent(
                        run_id=run_id,
                        event_type=EventType.BROWSER_CLEANUP,
                        status="cleaned",
                        modality=ExecutionMode.BROWSER.value,
                    )
                )
        finally:
            try:
                if desktop is not None:
                    desktop.close()
            finally:
                terminate_workspace(workspace)

    try:
        ensure_deadline(deadline)
        workspace = create_workspace(run_id, root, request.input_paths, limits=limits)
        ensure_deadline(deadline)
        sink.emit(
            TraceEvent(
                run_id=run_id,
                event_type=EventType.WORKSPACE_STARTED,
                status="started",
                workspace_id=workspace.mission_id,
            )
        )
        if manifest.browser.ready() and not lazy_browser:
            if not request.fixture_root:
                raise UnsupportedExecutionError(
                    "browser execution requires an isolated fixture root",
                    code="browser_isolation_blocked",
                )
            from virtual_insanity.browser.session import BrowserSession

            remaining = ensure_deadline(deadline)
            browser = BrowserSession()
            start_t = time.monotonic()
            browser_started = browser.start(request.fixture_root, timeout_seconds=remaining)
            browser_start_ms = round((time.monotonic() - start_t) * 1000, 3)
            workspace.browser_session = browser  # type: ignore[attr-defined]
            snapshot = (
                browser_started.get("snapshot") if isinstance(browser_started, dict) else None
            )
            if isinstance(snapshot, dict):
                browser_initial = {
                    "tool_id": "browser_observe",
                    "ok": True,
                    "action_id": "act-0000",
                    "arguments": {},
                    "output": snapshot,
                    "observation_id": "obs-000",
                }
            sink.emit(
                TraceEvent(
                    run_id=run_id,
                    event_type=EventType.BROWSER_STARTED,
                    status="started",
                    modality=ExecutionMode.BROWSER.value,
                    workspace_id=workspace.mission_id,
                    duration_ms=browser_start_ms,
                )
            )
        if manifest.visual.ready() and not lazy_visual:
            from virtual_insanity.desktop.session import DesktopSession

            remaining = ensure_deadline(deadline)
            record = None
            if os.environ.get("VI_VISUAL_RECORD", "").lower() in {"1", "true", "yes"}:
                record = root / "visual" / run_id
            staging = workspace.root / "private" / "desktop"
            desktop = DesktopSession()
            desktop.configure_mission_guard(
                objective=request.objective,
                require_nonempty_document=(
                    True
                    if (
                        request.acceptance is not None
                        and bool(request.acceptance.required_artifact_contains)
                    )
                    else None
                ),
            )
            start_t = time.monotonic()
            started_obs = desktop.start(
                apps=list(request.visual_apps or ["fixture"]),
                mission=request.visual_mission or "click",
                layout_seed=request.visual_layout_seed,
                timeout_seconds=remaining,
                record_dir=record,
                staging_dir=staging,
            )
            desktop_start_ms = round((time.monotonic() - start_t) * 1000, 3)
            workspace.desktop_session = desktop  # type: ignore[attr-defined]
            desktop_initial = {
                "tool_id": "desktop_observe",
                "ok": True,
                "action_id": "act-0000",
                "arguments": {},
                "output": started_obs,
                "observation_id": started_obs.get("observation_id"),
            }
            sink.emit(
                TraceEvent(
                    run_id=run_id,
                    event_type=EventType.DESKTOP_STARTED,
                    status="started",
                    modality=ExecutionMode.VISUAL.value,
                    workspace_id=workspace.mission_id,
                    screenshot_ref=str(started_obs.get("observation_id")),
                    observation_generation=int(started_obs.get("generation") or 0),
                    model_id=desktop.vision_model,
                    duration_ms=desktop_start_ms,
                )
            )
    except BudgetExceededError as exc:
        cleanup_startup()
        now = _now()
        sink.emit(
            TraceEvent(
                run_id=run_id,
                event_type=EventType.MISSION_FAILED,
                status="failed",
                error_class=type(exc).__name__,
            )
        )
        return MissionResult(
            run_id=run_id,
            status=TerminalStatus.FAILED,
            output={},
            error=MissionError(code=exc.code, message=str(exc)),
            steps_executed=0,
            started_at=started_at,
            completed_at=now,
            duration_ms=max(0.0, (now - started_at).total_seconds() * 1000),
            dry_run=False,
            verification_status=VerificationStatus.UNVERIFIED,
        )
    except WorkspaceError as exc:
        cleanup_startup()
        now = _now()
        sink.emit(
            TraceEvent(
                run_id=run_id,
                event_type=EventType.MISSION_FAILED,
                status="failed",
                error_class=type(exc).__name__,
            )
        )
        return MissionResult(
            run_id=run_id,
            status=TerminalStatus.REJECTED,
            output={},
            error=MissionError(code=exc.code, message=str(exc)),
            steps_executed=0,
            started_at=started_at,
            completed_at=now,
            duration_ms=max(0.0, (now - started_at).total_seconds() * 1000),
            dry_run=False,
            verification_status=VerificationStatus.UNVERIFIED,
        )
    except Exception:
        cleanup_startup()
        raise
    initial: GraphState = {
        "run_id": run_id,
        "dry_run": False,
        "objective": request.objective,
        "max_steps": request.max_steps,
        "timeout_seconds": request.timeout_seconds,
        "max_model_calls": request.max_model_calls,
        "max_tool_calls": request.max_tool_calls,
        "max_tokens": request.max_tokens,
        "steps_executed": 0,
        "status": "pending",
        "output": {},
        "error": None,
        "started_at": started_at.isoformat(),
        "completed_at": None,
        "deadline_monotonic": deadline,
        "observations": [],
        "recovery_counts": {},
        "workspace_write": request.workspace_write,
    }
    compiled = compile_agent_graph()
    recursion_limit = min(request.max_steps * 10 + 24, AGENT_RECURSION_CEILING)
    try:
        final_state = cast(
            GraphState,
            compiled.invoke(
                initial,
                config={
                    "recursion_limit": recursion_limit,
                    "configurable": {
                        "trace_sink": sink,
                        "provider": provider,
                        "policy": resolved_policy,
                        "workspace": workspace,
                        "workspace_write": request.workspace_write,
                        "desktop_transfer": request.desktop_transfer,
                        "acceptance": request.acceptance,
                        "grader_id": request.grader_id,
                        "working_state": settings.experimental_working_state,
                        "execution_strategy": settings.execution_strategy,
                        "conversation_continuity": settings.experimental_conversation_continuity,
                        "progress_recovery": settings.experimental_progress_recovery,
                        "output_schema": request.output_schema,
                        "capabilities": manifest,
                        "required_capabilities": tuple(
                            set(request.required_capabilities)
                            | ({request.execution_mode.value} if request.execution_mode else set())
                            | ({"visual"} if request.visual_only else set())
                            | (
                                set()
                                if request.adaptive_routing
                                else {
                                    name
                                    for name, enabled in (
                                        ("browser", request.browser_requested()),
                                        ("research", request.research_requested()),
                                        ("visual", request.visual_requested()),
                                    )
                                    if enabled
                                    and (
                                        request.allowed_modalities is None
                                        or (
                                            ExecutionMode.PROGRAMMATIC
                                            if name == "research"
                                            else ExecutionMode(name)
                                        )
                                        in request.allowed_modalities
                                    )
                                }
                            )
                        ),
                        "lazy_sessions": lazy_sessions,
                        "mission_request": request,
                        "data_root": root,
                        "vi_browser_session": browser,
                        "vi_desktop_session": desktop,
                        "browser_initial_observation": browser_initial,
                        "desktop_initial_observation": desktop_initial,
                        "research_budget": ResearchBudget() if manifest.research.ready() else None,
                    },
                },
            ),
        )
        if workspace is not None:
            browser = browser or getattr(workspace, "browser_session", None)
            desktop = desktop or getattr(workspace, "desktop_session", None)
        result = _result_from_state(final_state, request)
        if (
            desktop is not None
            and workspace is not None
            and os.environ.get("VI_VISUAL_DIAGNOSTICS", "0").lower() in {"1", "true", "yes"}
        ):
            diagnostic_path = workspace.root / "private" / "desktop" / "diagnostics.json"
            diagnostic_path.parent.mkdir(parents=True, exist_ok=True)
            diagnostic_path.write_text(
                json.dumps(
                    {
                        "run_id": run_id,
                        "observations": final_state.get("observations") or [],
                        "model_usage": final_state.get("model_usage") or [],
                        "model_calls": final_state.get("model_calls"),
                        "tool_calls": final_state.get("tool_calls"),
                        "tokens_used": final_state.get("tokens_used"),
                        "tokens_usage_known": final_state.get("tokens_usage_known"),
                    },
                    default=str,
                ),
                encoding="utf-8",
            )
        timed_out = result.error is not None and result.error.code == "budget_exceeded"
        if timed_out:
            terminate_workspace(workspace)
            sink.emit(
                TraceEvent(
                    run_id=run_id,
                    event_type=EventType.OPERATION_CANCELLED,
                    status="cancelled",
                    error_class="budget_exceeded",
                )
            )
        elif request.output_dir and workspace is not None and result.artifacts:
            ensure_deadline(deadline)
            export_artifacts(workspace, Path(request.output_dir))
        if browser is not None:
            sink.emit(
                TraceEvent(
                    run_id=run_id,
                    event_type=EventType.BROWSER_COMPLETED,
                    status="completed",
                    modality=ExecutionMode.BROWSER.value,
                )
            )
        if desktop is not None:
            if workspace is not None:
                desktop.export_eval_state(workspace.root / "private" / "desktop" / "state.json")
            sink.emit(
                TraceEvent(
                    run_id=run_id,
                    event_type=EventType.DESKTOP_COMPLETED,
                    status="completed",
                    modality=ExecutionMode.VISUAL.value,
                )
            )
        if workspace is not None:
            sink.emit(
                TraceEvent(
                    run_id=run_id,
                    event_type=EventType.WORKSPACE_COMPLETED,
                    status="completed",
                    workspace_id=workspace.mission_id,
                )
            )
        sink.emit(
            TraceEvent(
                run_id=run_id,
                event_type=EventType.MISSION_COMPLETED
                if result.status is TerminalStatus.SUCCEEDED
                else EventType.MISSION_FAILED
                if result.status is TerminalStatus.FAILED
                else EventType.MISSION_COMPLETED,
                status=result.status.value,
                verification_status=result.verification_status.value,
            )
        )
        return result
    except TraceStorageError:
        raise
    except GraphRecursionError as exc:
        sink.emit(
            TraceEvent(
                run_id=run_id,
                event_type=EventType.MISSION_FAILED,
                status="failed",
                error_class="budget_exceeded",
            )
        )
        now = _now()
        started_at = datetime.fromisoformat(initial["started_at"])
        return MissionResult(
            run_id=run_id,
            status=TerminalStatus.FAILED,
            output={},
            error=MissionError(code="budget_exceeded", message=str(exc)[:200]),
            steps_executed=int(initial.get("steps_executed") or 0),
            started_at=started_at,
            completed_at=now,
            duration_ms=max(0.0, (now - started_at).total_seconds() * 1000),
            dry_run=False,
            verification_status=VerificationStatus.UNVERIFIED,
        )
    except UnsupportedExecutionError as exc:
        sink.emit(
            TraceEvent(
                run_id=run_id,
                event_type=EventType.MISSION_FAILED,
                status="failed",
                error_class=type(exc).__name__,
            )
        )
        now = _now()
        started_at = datetime.fromisoformat(initial["started_at"])
        return MissionResult(
            run_id=run_id,
            status=TerminalStatus.BLOCKED,
            output={},
            error=MissionError(code=exc.code, message=str(exc)),
            steps_executed=0,
            started_at=started_at,
            completed_at=now,
            duration_ms=max(0.0, (now - started_at).total_seconds() * 1000),
            dry_run=False,
        )
    except VirtualInsanityError as exc:
        sink.emit(
            TraceEvent(
                run_id=run_id,
                event_type=EventType.MISSION_FAILED,
                status="failed",
                error_class=type(exc).__name__,
            )
        )
        now = _now()
        started_at = datetime.fromisoformat(initial["started_at"])
        return MissionResult(
            run_id=run_id,
            status=TerminalStatus.FAILED,
            output={},
            error=MissionError(code=exc.code, message=str(exc)),
            steps_executed=0,
            started_at=started_at,
            completed_at=now,
            duration_ms=max(0.0, (now - started_at).total_seconds() * 1000),
            dry_run=False,
        )
    finally:
        if workspace is not None:
            browser = browser or getattr(workspace, "browser_session", None)
            desktop = desktop or getattr(workspace, "desktop_session", None)
        try:
            if browser is not None:
                browser.close()
                sink.emit(
                    TraceEvent(
                        run_id=run_id,
                        event_type=EventType.BROWSER_CLEANUP,
                        status="cleaned",
                        modality=ExecutionMode.BROWSER.value,
                    )
                )
        finally:
            try:
                if desktop is not None:
                    try:
                        if workspace is not None:
                            desktop.export_eval_state(
                                workspace.root / "private" / "desktop" / "state.json"
                            )
                    finally:
                        desktop.close()
                    sink.emit(
                        TraceEvent(
                            run_id=run_id,
                            event_type=EventType.DESKTOP_CLEANUP,
                            status="cleaned",
                            modality=ExecutionMode.VISUAL.value,
                        )
                    )
            finally:
                terminate_workspace(workspace)
