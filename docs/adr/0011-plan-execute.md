# ADR 0011 — Optional plan-and-execute inside LangGraph

## Status

Accepted (Sprint 3.2)

## Context

Sprint 3.1 ReAct remains the default executor. Complex browser missions still fail from premature finish, oscillation, and missing artifacts. A second agent framework is out of scope.

## Decision

Add an explicit `plan_execute` strategy: a `plan` node produces a validated `MissionPlan`, then the existing reason/authorize/execute loop runs. Plans cannot grant permissions or change budgets. Invalid plans fall back to ReAct. Automatic strategy selection is not enabled.

## Consequences

Planning calls consume the same model/step budget. Default `react` preserves Sprint 3.1 behavior. Live Config C in Sprint 3.2 improved navigation tasks but did not qualify hybrid artifact missions.
