# Status

**Version:** 0.1.0
**Active sprint:** Sprint 1 — Agent Core
**Maturity:** Bounded LangGraph agent with scripted and local Ollama providers; not a computer-use agent.

## Implemented

- uv-managed package `virtual-insanity` and CLI `vi-agent`
- Smoke dry-run graph (Sprint 0 path preserved)
- Agent graph: initialize → reason → authorize → execute → observe → verify → recover → finalize
- Scripted provider and local Ollama provider
- Four read-only programmatic tools behind deterministic authorization
- Monotonic deadlines, path-contained traces, telemetry restrictions at entry points
- Doctor checks, unit/integration/security/eval tests, optional live Ollama qualification

## Tested

Deterministic suite (scripted provider and smoke). Separate live Ollama qualification on `hf-qwen3-0.6b-bf16:50968a4` recorded in the Sprint 1 implementation report. Scripted success is **not** a claim of general agent competence.

## Planned

Programmatic adapter expansion, browser, visual, GAIA, OSWorld, Reeprov adapter, SDK, durable checkpoints.

## Known limitations

- Not a computer-use agent (no browser/desktop)
- Cloud inference not implemented
- In-memory graph only; no checkpoint recovery
- License pending owner approval
- Hosted GitHub Actions has not been re-run for this sprint on a remote

## Blockers

Publication, remotes push authorization beyond existing origin, and license approval require the owner.

## Next sprint

Sprint 2 — Programmatic Execution: broader allowlisted tools and sandbox policy, still without browser/visual control.
