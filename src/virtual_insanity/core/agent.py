"""Bounded LangGraph agent: propose, authorize, execute, verify, recover."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any, Literal, cast

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from virtual_insanity.core.contracts import (
    ActionRequest,
    MissionError,
    MissionRequest,
    MissionResult,
    PermissionClass,
    TerminalStatus,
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
)
from virtual_insanity.core.limits import bounded_timeout, deadline_monotonic, ensure_deadline
from virtual_insanity.core.state import GraphState
from virtual_insanity.execution.policy import ExecutionPolicy, authorize_action, load_policy
from virtual_insanity.models.base import ModelProvider, ModelRequest
from virtual_insanity.observability.events import EventType, TraceEvent
from virtual_insanity.observability.local_sink import TraceSink
from virtual_insanity.privacy import apply_external_telemetry_restrictions
from virtual_insanity.tools.registry import execute_tool, get_registry

INIT_NODE = "initialize"
REASON_NODE = "reason"
AUTHORIZE_NODE = "authorize"
EXECUTE_NODE = "execute"
OBSERVE_NODE = "observe"
VERIFY_NODE = "verify"
RECOVER_NODE = "recover"
FINALIZE_NODE = "finalize"
MAX_RECOVERY_ATTEMPTS = 2
AGENT_RECURSION_CEILING = 64
Route = Literal[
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


def _emit(config: RunnableConfig, **kwargs: Any) -> None:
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
    }


def _fingerprint(tool_id: str, arguments: dict[str, Any]) -> str:
    blob = json.dumps({"tool_id": tool_id, "arguments": arguments}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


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
    policy = _policy(config)
    if not policy.allow_non_dry_run:
        raise UnsupportedExecutionError(
            "live execution is not implemented; rerun with --dry-run",
            code="live_execution_blocked",
        )
    provider = _provider(config)
    identity = provider.describe()
    _emit(
        config,
        run_id=run_id,
        event_type=EventType.NODE_COMPLETED,
        status="completed",
        node_id=INIT_NODE,
        provider=identity.provider,
        model_id=identity.model_id,
    )
    return {
        "started_at": _now().isoformat(),
        "status": "initialized",
        "steps_executed": 0,
        "model_calls": 0,
        "tool_calls": 0,
        "tokens_used": 0,
        "observations": [],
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
        "deadline_monotonic": deadline_monotonic(float(state["timeout_seconds"])),
    }


def reason(state: GraphState, config: RunnableConfig) -> GraphState:
    run_id = state["run_id"]
    try:
        remaining = ensure_deadline(float(state["deadline_monotonic"]))
        if int(state.get("model_calls", 0)) >= int(state["max_model_calls"]):
            raise BudgetExceededError("model-call budget exhausted")
        if int(state.get("tokens_used", 0)) >= int(state["max_tokens"]):
            raise BudgetExceededError("token budget exhausted")
        if int(state.get("steps_executed", 0)) >= int(state["max_steps"]):
            raise BudgetExceededError("step budget exhausted")
        _emit(
            config,
            run_id=run_id,
            event_type=EventType.MODEL_STARTED,
            status="started",
            node_id=REASON_NODE,
            provider=state.get("provider_name"),
            model_id=state.get("model_id"),
        )
        provider = _provider(config)
        timeout = bounded_timeout(remaining, float(state["deadline_monotonic"]))
        completion = provider.complete(
            ModelRequest(
                run_id=run_id,
                objective=state["objective"],
                timeout_seconds=timeout,
                tool_ids=sorted(get_registry()),
                observations=list(state.get("observations") or []),
                last_error_class=state.get("last_error_class"),
            )
        )
        ensure_deadline(float(state["deadline_monotonic"]))
        tokens = completion.prompt_tokens + completion.completion_tokens
        used_tokens = int(state.get("tokens_used", 0)) + tokens
        if used_tokens > int(state["max_tokens"]):
            raise BudgetExceededError("token budget exhausted")
        proposal = completion.model_dump()
        _emit(
            config,
            run_id=run_id,
            event_type=EventType.MODEL_COMPLETED,
            status="completed",
            node_id=REASON_NODE,
            provider=completion.provider,
            model_id=completion.model_id,
        )
        _emit(
            config,
            run_id=run_id,
            event_type=EventType.BUDGET,
            status="consumed",
            budget_name="tokens",
            budget_used=used_tokens,
            budget_limit=int(state["max_tokens"]),
        )
        if completion.kind == "tool":
            _emit(
                config,
                run_id=run_id,
                event_type=EventType.TOOL_PROPOSED,
                status="proposed",
                tool_id=completion.tool_id,
            )
        return {
            "proposal": proposal,
            "model_calls": int(state.get("model_calls", 0)) + 1,
            "steps_executed": int(state.get("steps_executed", 0)) + 1,
            "tokens_used": used_tokens,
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
        return {
            "proposal": {"kind": "invalid"},
            "model_calls": int(state.get("model_calls", 0)) + 1,
            "steps_executed": int(state.get("steps_executed", 0)) + 1,
            "last_error_class": exc.code,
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
    if kind == "finish":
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
            tool_id=tool_id or None,
            decision="deny",
            error_class="unknown_tool",
        )
        return {
            "authorized": False,
            "last_error_class": "unknown_tool",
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
    action = ActionRequest(
        action_id=f"{run_id}-{state.get('tool_calls', 0)}",
        modality=spec.modality,
        tool_id=spec.tool_id,
        arguments={},
        permission=requested,
    )
    try:
        authorize_action(action, _policy(config), registry=registry)
    except (AuthorizationError, UnsupportedExecutionError) as exc:
        _emit(
            config,
            run_id=run_id,
            event_type=EventType.AUTH_DECISION,
            status="denied",
            tool_id=spec.tool_id,
            decision="deny",
            error_class=type(exc).__name__,
        )
        return {
            "authorized": False,
            "last_error_class": exc.code,
            "status": "unauthorized",
            "continue_loop": True,
        }
    fingerprint = _fingerprint(spec.tool_id, arguments)
    if fingerprint == state.get("last_fingerprint"):
        return _fail(state, "stalled_actions", "repeated action sequence detected")
    _emit(
        config,
        run_id=run_id,
        event_type=EventType.AUTH_DECISION,
        status="authorized",
        tool_id=spec.tool_id,
        decision="allow",
    )
    return {
        "authorized": True,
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
        _emit(
            config,
            run_id=run_id,
            event_type=EventType.TOOL_STARTED,
            status="started",
            tool_id=tool_id,
        )
        timeout = bounded_timeout(spec.timeout_seconds, float(state["deadline_monotonic"]))
        output = execute_tool(spec, arguments, timeout_seconds=min(timeout, remaining))
        _emit(
            config,
            run_id=run_id,
            event_type=EventType.TOOL_COMPLETED,
            status="completed",
            tool_id=tool_id,
        )
        observation = {"tool_id": tool_id, "ok": True, "output": output}
        return {
            "last_observation": observation,
            "tool_calls": int(state.get("tool_calls", 0)) + 1,
            "status": "executed",
            "continue_loop": True,
            "error": None,
        }
    except ToolError as exc:
        tool_id = str((state.get("proposal") or {}).get("tool_id") or "")
        _emit(
            config,
            run_id=run_id,
            event_type=EventType.TOOL_FAILED,
            status="failed",
            tool_id=tool_id or None,
            error_class=type(exc).__name__,
        )
        return {
            "last_observation": {"tool_id": tool_id, "ok": False, "error_class": exc.code},
            "tool_calls": int(state.get("tool_calls", 0)) + 1,
            "last_error_class": exc.code,
            "status": "tool_failed",
            "continue_loop": True,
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
        tool_id=str(observation.get("tool_id")) if observation.get("tool_id") else None,
    )
    failed = observation.get("ok") is False
    return {
        "observations": history,
        "status": "observed",
        "continue_loop": True,
        "last_error_class": str(observation.get("error_class")) if failed else None,
    }


def after_observe(state: GraphState) -> Route:
    observation = state.get("last_observation") or {}
    if observation.get("ok") is False:
        return "recover"
    return "verify"


def verify(state: GraphState, config: RunnableConfig) -> GraphState:
    run_id = state["run_id"]
    proposal = state.get("proposal") or {}
    if proposal.get("kind") == "finish":
        unsupported = bool(proposal.get("unsupported"))
        answer = proposal.get("answer")
        answer_ok = isinstance(answer, str) and bool(answer.strip())
        outcome = "rejected" if unsupported or not answer_ok else "passed"
        status = (
            TerminalStatus.REJECTED.value
            if outcome == "rejected"
            else TerminalStatus.SUCCEEDED.value
        )
        _emit(
            config,
            run_id=run_id,
            event_type=EventType.VERIFY,
            status=outcome,
            verify_outcome=outcome,
        )
        if outcome == "passed" and isinstance(answer, str):
            output = {"answer": answer.strip()}
        else:
            output = {}
        return {
            "verify_outcome": outcome,
            "finish_answer": answer if isinstance(answer, str) else None,
            "unsupported": unsupported,
            "continue_loop": False,
            "status": status,
            "output": output
            if outcome == "passed"
            else {"message": "objective unsupported or unverified"},
            "error": None
            if outcome == "passed"
            else {
                "code": "unsupported_or_unverified",
                "message": "mission was not verified as complete",
            },
        }
    if int(state.get("steps_executed", 0)) >= int(state["max_steps"]):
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
    if state.get("continue_loop"):
        return "reason"
    return "finalize"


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
        error_class=code,
    )
    if attempt > MAX_RECOVERY_ATTEMPTS:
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
    if state.get("continue_loop"):
        return "reason"
    return "finalize"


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
    )
    return {"completed_at": completed.isoformat(), "status": status, "continue_loop": False}


def build_agent_graph() -> StateGraph[GraphState]:
    graph: StateGraph[GraphState] = StateGraph(GraphState)
    graph.add_node(INIT_NODE, initialize)
    graph.add_node(REASON_NODE, reason)
    graph.add_node(AUTHORIZE_NODE, authorize)
    graph.add_node(EXECUTE_NODE, execute)
    graph.add_node(OBSERVE_NODE, observe)
    graph.add_node(VERIFY_NODE, verify)
    graph.add_node(RECOVER_NODE, recover)
    graph.add_node(FINALIZE_NODE, finalize)
    graph.add_edge(START, INIT_NODE)
    graph.add_edge(INIT_NODE, REASON_NODE)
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
        {"reason": REASON_NODE, "finalize": FINALIZE_NODE},
    )
    graph.add_conditional_edges(
        RECOVER_NODE,
        after_recover,
        {"reason": REASON_NODE, "finalize": FINALIZE_NODE},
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
    return MissionResult(
        run_id=request.require_run_id(),
        status=status,
        output=dict(state.get("output") or {}),
        error=error,
        steps_executed=int(state.get("steps_executed", 0)),
        started_at=started,
        completed_at=completed,
        duration_ms=max(0.0, (completed - started).total_seconds() * 1000),
        dry_run=request.dry_run,
    )


def run_agent_mission(
    request: MissionRequest,
    sink: TraceSink,
    *,
    provider: ModelProvider,
    policy: ExecutionPolicy | None = None,
) -> MissionResult:
    apply_external_telemetry_restrictions()
    run_id = request.require_run_id()
    sink.emit(TraceEvent(run_id=run_id, event_type=EventType.MISSION_STARTED, status="started"))
    sink.emit(TraceEvent(run_id=run_id, event_type=EventType.MISSION_VALIDATED, status="validated"))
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
        "started_at": _now().isoformat(),
        "completed_at": None,
        "deadline_monotonic": deadline_monotonic(request.timeout_seconds),
        "observations": [],
        "recovery_counts": {},
    }
    compiled = compile_agent_graph()
    recursion_limit = min(request.max_steps * 8, AGENT_RECURSION_CEILING)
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
                        "policy": policy or load_policy(),
                    },
                },
            ),
        )
        result = _result_from_state(final_state, request)
        sink.emit(
            TraceEvent(
                run_id=run_id,
                event_type=EventType.MISSION_COMPLETED
                if result.error is None
                else EventType.MISSION_FAILED,
                status=result.status.value,
            )
        )
        return result
    except TraceStorageError:
        raise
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
        started = datetime.fromisoformat(initial["started_at"])
        return MissionResult(
            run_id=run_id,
            status=TerminalStatus.BLOCKED,
            output={},
            error=MissionError(code=exc.code, message=str(exc)),
            steps_executed=0,
            started_at=started,
            completed_at=now,
            duration_ms=max(0.0, (now - started).total_seconds() * 1000),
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
        started = datetime.fromisoformat(initial["started_at"])
        return MissionResult(
            run_id=run_id,
            status=TerminalStatus.FAILED,
            output={},
            error=MissionError(code=exc.code, message=str(exc)),
            steps_executed=0,
            started_at=started,
            completed_at=now,
            duration_ms=max(0.0, (now - started).total_seconds() * 1000),
            dry_run=False,
        )
