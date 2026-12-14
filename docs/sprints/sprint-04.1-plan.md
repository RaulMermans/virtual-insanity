# Sprint 4.1 plan — Multimodal research and GAIA qualification

**Branch:** `sprint/04.1-multimodal-research`  
**Status:** Implemented. Do not start Sprint 5. Do not submit the scoring service.

## Starting constraint

Preserve Sprint 4 evidence, private GAIA manifests, and the qualified ReAct profile (`qwen3-coder:30b`, digest `06c1097…`, `ollama_tools`). Plan-and-Execute stays experimental.

## Scope

1. Research HTTP: no credential forwarding, reject credentialed/POST redirects, chain limits, reject truncated bodies, HTTP vs tool budgets.
2. Brave Search only when an authorized key is present; otherwise BLOCKED.
3. Safe PNG/MP3/PY/XLSX ingest with per-format limits.
4. Read-only Excel and Python source inspection (`python_execute` remains blocked).
5. Local image/audio tools fail-closed unless a local engine is present (no unapproved downloads).
6. GAIA fingerprint, new run directories, submit-only (no scoring POST this sprint).
7. Benchmark-source restrictions at research-tool boundaries.
8. Compact live qualification, then a new official 20-task assessment.
9. Space staging readiness (model repo is not a Space). Do not publish.

## Non-goals

Sprint 5 visual desktop, unrestricted Chromium internet, IRIS/Reeprov/HALO/AAO, a second orchestrator.
