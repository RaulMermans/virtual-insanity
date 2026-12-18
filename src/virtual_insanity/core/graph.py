"""Compiled LangGraph runtime: smoke dry-run plus agent dispatch."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from virtual_insanity.core.contracts import (
    MissionError,
    MissionRequest,
    MissionResult,
    TerminalStatus,
)
from virtual_insanity.core.errors import (
    BudgetExceededError,
    TraceStorageError,
    UnsupportedExecutionError,
    VirtualInsanityError,
)
from virtual_insanity.core.limits import deadline_monotonic, ensure_deadline
from virtual_insanity.core.state import GraphState
from virtual_insanity.execution.policy import require_dry_run
from virtual_insanity.models.base import ModelProvider
from virtual_insanity.observability.events import EventType, TraceEvent
from virtual_insanity.observability.local_sink import TraceSink
from virtual_insanity.privacy import apply_external_telemetry_restrictions

SMOKE_NODE = "smoke"
INIT_NODE = "initialize"
FINALIZE_NODE = "finalize"
GRAPH_RECURSION_CEILING = 24


def _now() -> datetime:
    return datetime.now(UTC)


def _sink(config: RunnableConfig) -> TraceSink:
    configurable = config.get("configurable") or {}
    sink = configurable.get("trace_sink")
    if sink is None:
        raise TraceStorageError("trace sink missing from graph config")
    return cast(TraceSink, sink)


def _emit(
    config: RunnableConfig,
    *,
    run_id: str,
    event_type: EventType,
    status: str,
    node_id: str | None = None,
    duration_ms: float | None = None,
    error_class: str | None = None,
) -> None:
    _sink(config).emit(
        TraceEvent(
            run_id=run_id,
            event_type=event_type,
            status=status,
            node_id=node_id,
            duration_ms=duration_ms,
            error_class=error_class,
        )
    )


def initialize(state: GraphState, config: RunnableConfig) -> GraphState:
    run_id = state["run_id"]
    started = _now()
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
        return {
            "status": TerminalStatus.FAILED.value,
            "error": {"code": exc.code, "message": str(exc)},
            "smoke_ok": False,
        }
    require_dry_run(bool(state.get("dry_run", False)))
    _emit(
        config,
        run_id=run_id,
        event_type=EventType.NODE_COMPLETED,
        status="completed",
        node_id=INIT_NODE,
    )
    return {
        "started_at": started.isoformat(),
        "status": "initialized",
        "steps_executed": 0,
        "smoke_ok": False,
        "error": None,
    }


def smoke(state: GraphState, config: RunnableConfig) -> GraphState:
    run_id = state["run_id"]
    started = _now()
    _emit(
        config,
        run_id=run_id,
        event_type=EventType.NODE_STARTED,
        status="started",
        node_id=SMOKE_NODE,
    )
    try:
        ensure_deadline(float(state["deadline_monotonic"]))
    except BudgetExceededError as exc:
        return {
            "status": TerminalStatus.FAILED.value,
            "error": {"code": exc.code, "message": str(exc)},
            "smoke_ok": False,
        }
    max_steps = int(state.get("max_steps", 1))
    steps = int(state.get("steps_executed", 0)) + 1
    if steps > max_steps:
        duration = (_now() - started).total_seconds() * 1000
        _emit(
            config,
            run_id=run_id,
            event_type=EventType.NODE_FAILED,
            status="failed",
            node_id=SMOKE_NODE,
            duration_ms=duration,
            error_class="BudgetExceededError",
        )
        return {
            "steps_executed": steps,
            "status": TerminalStatus.FAILED.value,
            "error": {"code": "budget_exceeded", "message": "max_steps exceeded"},
            "smoke_ok": False,
        }
    duration = (_now() - started).total_seconds() * 1000
    _emit(
        config,
        run_id=run_id,
        event_type=EventType.NODE_COMPLETED,
        status="completed",
        node_id=SMOKE_NODE,
        duration_ms=duration,
    )
    return {
        "steps_executed": steps,
        "smoke_ok": True,
        "status": "smoke_ok",
        "output": {
            "message": "Virtual Insanity smoke path completed",
            "node": SMOKE_NODE,
            "side_effects": False,
        },
    }


def finalize(state: GraphState, config: RunnableConfig) -> GraphState:
    run_id = state["run_id"]
    started = _now()
    _emit(
        config,
        run_id=run_id,
        event_type=EventType.NODE_STARTED,
        status="started",
        node_id=FINALIZE_NODE,
    )
    completed = _now()
    dry_run = bool(state.get("dry_run", False))
    smoke_ok = bool(state.get("smoke_ok", False))
    if state.get("error"):
        terminal = TerminalStatus.FAILED.value
    elif smoke_ok and dry_run:
        terminal = TerminalStatus.DRY_RUN_COMPLETED.value
    else:
        terminal = TerminalStatus.BLOCKED.value
    duration = (completed - started).total_seconds() * 1000
    _emit(
        config,
        run_id=run_id,
        event_type=EventType.NODE_COMPLETED,
        status="completed",
        node_id=FINALIZE_NODE,
        duration_ms=duration,
    )
    return {
        "completed_at": completed.isoformat(),
        "status": terminal,
    }


def build_graph() -> StateGraph[GraphState]:
    graph: StateGraph[GraphState] = StateGraph(GraphState)
    graph.add_node(INIT_NODE, initialize)
    graph.add_node(SMOKE_NODE, smoke)
    graph.add_node(FINALIZE_NODE, finalize)
    graph.add_edge(START, INIT_NODE)
    graph.add_edge(INIT_NODE, SMOKE_NODE)
    graph.add_edge(SMOKE_NODE, FINALIZE_NODE)
    graph.add_edge(FINALIZE_NODE, END)
    return graph


def compile_graph() -> CompiledStateGraph[GraphState]:
    return build_graph().compile()


def _result_from_state(state: GraphState, request: MissionRequest) -> MissionResult:
    started = datetime.fromisoformat(state["started_at"])
    completed_raw = state.get("completed_at")
    completed = datetime.fromisoformat(completed_raw) if completed_raw else _now()
    status = TerminalStatus(state.get("status", TerminalStatus.FAILED.value))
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


def run_mission(
    request: MissionRequest,
    sink: TraceSink,
    *,
    provider: ModelProvider | None = None,
    policy: object | None = None,
    data_dir: Path | None = None,
) -> MissionResult:
    """Execute smoke (dry-run) or the bounded agent graph (live)."""

    apply_external_telemetry_restrictions()
    if not request.dry_run:
        from virtual_insanity.core.agent import run_agent_mission
        from virtual_insanity.execution.policy import ExecutionPolicy, load_policy

        if provider is None:
            now = _now()
            return MissionResult(
                run_id=request.require_run_id(),
                status=TerminalStatus.BLOCKED,
                output={},
                error=MissionError(
                    code="provider_required",
                    message="live execution requires an explicit model provider",
                ),
                steps_executed=0,
                started_at=now,
                completed_at=now,
                duration_ms=0.0,
                dry_run=False,
            )
        from virtual_insanity.config import load_settings

        settings = load_settings()
        if isinstance(policy, ExecutionPolicy):
            resolved_policy = policy
        else:
            resolved_policy = load_policy(settings.resolved_policy_path())
        return run_agent_mission(
            request,
            sink,
            provider=provider,
            policy=resolved_policy,
            data_dir=data_dir if data_dir is not None else settings.resolved_data_dir(),
        )

    run_id = request.require_run_id()
    sink.emit(TraceEvent(run_id=run_id, event_type=EventType.MISSION_STARTED, status="started"))
    sink.emit(TraceEvent(run_id=run_id, event_type=EventType.MISSION_VALIDATED, status="validated"))
    initial: GraphState = {
        "run_id": run_id,
        "dry_run": request.dry_run,
        "max_steps": request.max_steps,
        "timeout_seconds": request.timeout_seconds,
        "deadline_monotonic": deadline_monotonic(request.timeout_seconds),
        "steps_executed": 0,
        "status": "pending",
        "output": {},
        "error": None,
        "smoke_ok": False,
        "started_at": _now().isoformat(),
        "completed_at": None,
    }
    recursion_limit = min(request.max_steps + 6, GRAPH_RECURSION_CEILING)
    compiled = compile_graph()
    try:
        final_state = cast(
            GraphState,
            compiled.invoke(
                initial,
                config={
                    "recursion_limit": recursion_limit,
                    "configurable": {"trace_sink": sink},
                },
            ),
        )
        result = _result_from_state(final_state, request)
        sink.emit(
            TraceEvent(
                run_id=run_id,
                event_type=EventType.MISSION_COMPLETED,
                status=result.status.value,
            )
        )
        return result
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
            dry_run=request.dry_run,
        )
    except TraceStorageError:
        raise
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
            dry_run=request.dry_run,
        )
