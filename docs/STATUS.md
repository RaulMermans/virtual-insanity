# Status

**Version:** 0.2.0
**Active sprint:** Sprint 2 — Programmatic Execution
**Maturity:** Bounded LangGraph programmatic agent with isolated workspaces; not a computer-use agent.

## Implemented

- Sprint 1 agent graph, scripted/Ollama providers, four synthetic tools
- Per-mission workspace, manifest, path/symlink/size limits
- File/CSV/JSON/PDF tools and workspace-scoped `artifact_write`
- Independent verification statuses and evidence
- CLI `--input` / `--output-dir`
- Packaged default policy in installed wheels
- Doctor checks for policy, workspace, and sandbox readiness

## Tested

Deterministic pytest (scripted provider, workspace attacks, eval JSONL). Wheel install of default policy. Live Ollama qualification is separate (`tests/live`, `evals/qualify.py`).

## Blocked

- `python_execute`: no approved isolated worker. Docker may be present; isolation is not claimed.
- Browser and visual modalities
- Cloud inference

## Known limitations

- Not a computer-use agent
- Small local models often cannot complete multi-tool financial missions
- License pending owner approval
- No durable checkpoints
- Hosted GitHub Actions not run for this sprint unless authorized

## Next sprint

Sprint 3 — Browser Execution (Playwright), only after Sprint 2 acceptance evidence exists.
