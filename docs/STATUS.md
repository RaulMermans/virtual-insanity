# Status

**Version:** 0.0.1  
**Active sprint:** Sprint 0 — Project Foundations  
**Maturity:** Project foundations established; deterministic runtime smoke path validated.

## Implemented

- uv-managed package `virtual-insanity` and CLI `vi-agent`
- `MissionRequest` / `MissionResult` / action contracts
- Compiled LangGraph smoke graph (`initialize` → `smoke` → `finalize`)
- Fail-closed policy (no live run, no adapters)
- Local JSONL traces
- Doctor checks
- Unit, integration, and security tests
- GitHub Actions workflow definition (not yet proven on hosted runners)

## Tested

Covered by the local suite (48 passed, 2026-12-12): contract validation, graph compile and dry-run, live-run rejection, trace persistence and failure surfacing, privacy of default traces, CLI help/version/doctor/dry-run/error exit codes, gitignore of runtime files. Command-level evidence: `docs/sprints/sprint-00-implementation-report.md`.

## Planned

Agent core, programmatic/browser/visual adapters, GAIA, OSWorld, Reeprov adapter, SDK, durable checkpoints.

## Known limitations

- No model calls
- No computer use
- In-memory graph only; no checkpoint recovery
- License pending owner approval
- Hosted GitHub Actions has not run until a remote exists

## Blockers

None for Sprint 0 implementation. Publication, remotes, and license approval require the owner.

## Next sprint

Sprint 1 — Agent Core: a bounded LangGraph planner with a real provider interface and still-blocked world actions.
