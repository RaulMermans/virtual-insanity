"""LangGraph state. Lightweight TypedDict; Pydantic stays at I/O boundaries."""

from __future__ import annotations

from typing import Any, TypedDict


class GraphState(TypedDict, total=False):
    run_id: str
    dry_run: bool
    objective: str
    max_steps: int
    timeout_seconds: float
    max_model_calls: int
    max_tool_calls: int
    max_tokens: int
    steps_executed: int
    model_calls: int
    tool_calls: int
    tokens_used: int
    tokens_usage_known: bool
    model_usage: list[dict[str, Any]]
    deadline_monotonic: float
    status: str
    started_at: str
    completed_at: str | None
    output: dict[str, Any]
    error: dict[str, str] | None
    smoke_ok: bool
    proposal: dict[str, Any] | None
    authorized: bool
    last_observation: dict[str, Any] | None
    observations: list[dict[str, Any]]
    recovery_counts: dict[str, int]
    last_fingerprint: str | None
    stall_count: int
    continue_loop: bool
    verify_outcome: str | None
    verification_status: str | None
    verification_evidence: list[dict[str, Any]]
    finish_answer: str | None
    unsupported: bool
    last_error_class: str | None
    last_error_detail: str | None
    provider_name: str | None
    model_id: str | None
    workspace_id: str | None
    authorized_capabilities: list[str]
    artifacts: list[dict[str, Any]]
    workspace_write: bool
    execution_complete: bool
    answer_generated: bool
    evidence_grounded: bool
    artifact_integrity: bool | None
    objective_correct: bool | None
    workspace_has_inputs: bool
    finish_disposition: str | None
    last_modality: str | None
    recommended_modality: str | None
    routing_recommendation: dict[str, Any] | None
    routing_decision: dict[str, Any] | None
    modality_transitions: list[str]
    attempted_modality_transitions: list[str]
    runtime_interventions: int
    protocol_repairs: int
    consecutive_invalid_responses: int
    completion_authority: str | None
    browser_enabled: bool
    visual_enabled: bool
    research_enabled: bool
    execution_strategy: str
    mission_plan: dict[str, Any] | None
    active_subgoal_id: str | None
    proposed_subgoal_completion: list[str]
    verified_subgoal_completion: list[str]
    required_artifact_fields: list[str]
    replan_count: int
    plan_calls: int
    action_fingerprints: list[str]
    progress_recovery: bool
    conversation_continuity: bool
