# Sprint 4.2 plan — GAIA completion

**Branch:** `sprint/04.2-gaia-completion`  
**Status:** Implementation. Do not start Sprint 5. Do not POST scores without approval.

## Preserve

Sprint 4.1 evidence, qualified ReAct profile, LangGraph-only orchestration.

## Scope

1. Official scoring file 404 fallback via huggingface_hub on `gaia-benchmark/GAIA` attachments only.
2. Brave only if a key is present and provider is explicit; otherwise BLOCKED.
3. Vision adapter on local Ollama (`qwen2.5vl:7b` if authorized).
4. faster-whisper small, local weights, no implicit downloads.
5. Failure classification, financial evidence-on-budget-fail, new frozen GAIA run.
6. Submission preview hash. Space staging audit. Report.

## Non-goals

Sprint 5 visual desktop, extra orchestrators, IRIS/Reeprov/HALO/AAO.
