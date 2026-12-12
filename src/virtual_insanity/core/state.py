"""LangGraph state. Lightweight TypedDict; Pydantic stays at I/O boundaries."""

from __future__ import annotations

from typing import Any, TypedDict


class GraphState(TypedDict, total=False):
    run_id: str
    dry_run: bool
    max_steps: int
    timeout_seconds: float
    steps_executed: int
    status: str
    started_at: str
    completed_at: str | None
    output: dict[str, Any]
    error: dict[str, str] | None
    smoke_ok: bool
