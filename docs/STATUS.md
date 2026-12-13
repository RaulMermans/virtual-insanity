# Status

**Version:** 0.2.2
**Active sprint:** Sprint 2.2 — Tool Intelligence
**Maturity:** Bounded LangGraph programmatic agent with selectable action protocols; not a computer-use agent. Not qualified for expanded browser autonomy.

## Implemented

- Sprint 2.1 runtime (verification, workspaces, isolation) preserved
- Complete compact model-facing tool schemas; structured validation errors
- Explicit protocols: `json_v1`, `json_v2`, `ollama_tools` (native calls translated, never auto-executed)
- Bounded context with prior arguments, tool results, and validation detail
- Optional experimental working state (`VI_EXPERIMENTAL_WORKING_STATE`)
- Optional output schema on the mission contract; one format-only rewrite
- Independent graders v1-r3 (semantic / format / evidence / artifact / complete); trajectory metrics from events
- Opt-in local diagnostics excluded from Git

## Tested

Deterministic pytest, security regressions, scripted JSONL, independent graders. Live Ollama via `evals/run_benchmark.py --protocol`.

## Blocked

- `python_execute`: no approved isolated worker
- Browser and visual modalities
- Cloud inference

## Known limitations

- Best frozen 20-task 30B native-tools run: **18/20** complete (`competence-v1-r3`); prior **15/20** (`r2`) kept
- Live 30B financial, held-out financial artifact, and fresh unseen financial: **pass**
- `unsupported-browser` still finishes instead of `unsupported` under the freeze
- Runtime verification is off in the qualification runner; false-positive verified rate is unknown
- Token consumption often unknown
- License pending owner approval

## Next sprint

Sprint 3 — Browser Execution (Playwright), only after stable live competence including held-out finance. Do not start from deterministic tests alone.
