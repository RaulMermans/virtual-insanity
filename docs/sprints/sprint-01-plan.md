# Sprint 1 plan — Agent Core

**Objective:** Turn the Sprint 0 deterministic runtime into a bounded, model-driven LangGraph agent without becoming a computer-use agent.

**Branch:** `sprint/01-agent-core`
**Depends on:** Sprint 0 evidence in `docs/sprints/sprint-00-implementation-report.md`

## In scope

1. Starting-state inspection and Sprint 0 regression baseline.
2. Foundation hardening from the Sprint 0 technical review.
3. Model-provider contract: scripted (offline) and local Ollama. Cloud disabled by default; no silent fallback.
4. Bounded LangGraph agent graph with authorize-before-execute.
5. Four safe, read-only programmatic tools.
6. Bounded recovery (max two attempts per failure class).
7. Extended local traces without prompts or private payloads.
8. CLI live path: `vi-agent run … --provider … --model …`
9. Deterministic tests plus optional live Ollama qualification.
10. Documentation and ADRs.

## Out of scope

Browser, visual desktop, arbitrary code/shell, long-term memory, multi-agent, RAG, GAIA, OSWorld, Reeprov, IRIS/HALO, AAO, public deployment, external side effects.

## Validation

`uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src`, `uv run pytest -q`, doctor, dry-run smoke, optional `--run-live-ollama`.
