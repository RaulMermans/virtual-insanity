# Sprint 6 plan — adaptive hybrid routing

**Date:** 2026-12-16
**Baseline:** Sprint 5.1 commit `28c6d9e` on the temporary Git metadata checkout. Historical result files remain frozen.

## Scope

1. Keep the existing LangGraph and tool registry. Treat a model tool proposal as a modality preference; validate the selected tool's trusted modality, mission enablement, policy authority, and remaining budget before execution.
2. Record typed routing decisions and bounded transitions. Reuse existing observations and workspace files when moving between modalities.
3. Offer lazy startup for explicitly optional browser and desktop capabilities. Required sessions retain their initial observation. All started sessions must close on termination.
4. Build a 15-case versioned suite with programmatic, browser, visual, and mixed missions. Grade answers, artifacts, and GUI state independently. Report baseline applicability and unrun cases separately.
5. Investigate editor saving and exact-once typing before qualifying graphical deliverables. Preserve historical visual failures.

## Gates

- `ruff check .`, `ruff format --check .`, `mypy src`, `pytest -q` with a writable uv cache.
- Targeted routing, authorization, switching, and lazy session tests.
- One live programmatic financial regression, one fixture-browser regression, and representative visual missions.
- Selective live hybrid browser/programmatic and programmatic/visual cases. A full-suite comparison is required before claiming the 80% target.

## Boundary

No host desktop, arbitrary commands, new planner, model change, permission expansion, GAIA submission, or publication. Desktop and browser sessions remain isolated from each other. Cross-environment file transfer requires a separate validated contract and is not assumed by this plan.
