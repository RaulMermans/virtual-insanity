# Sprint 2 plan — Programmatic Execution

**Objective:** Extend the Sprint 1 LangGraph agent with isolated workspaces, allowlisted file/data tools, independent verification, and honest sandbox reporting.

**Dependencies:** Sprint 1 (`583bdb2` / `main` `5af02eb`).

**Out of scope:** Browser, visual computer use, GAIA, OSWorld, FastAPI, MCP, Reeprov ingestion, durable checkpoints, `python_execute` without a tested isolation boundary.

## Workstreams

1. Sprint 1 hardening (verification, deadlines, provider transport, policy, traces, wheel policy resource).
2. Per-mission workspace with manifests and path safety.
3. Typed programmatic tools plus artifact writes behind explicit workspace-write consent.
4. Evaluation cases, CLI `--input` / `--output-dir`, doctor workspace/sandbox checks.
5. Bounded local model qualification. No model downloads.

## Acceptance

See `docs/sprints/sprint-02-implementation-report.md`.
