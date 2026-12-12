# Status

**Version:** 0.2.1
**Active sprint:** Sprint 2.1 — Agent Reliability and Model Qualification
**Maturity:** Bounded LangGraph programmatic agent with isolated workspaces and independent evaluation; not a computer-use agent. Not qualified for expanded browser autonomy until live competence targets are met.

## Implemented

- Sprint 1–2 graph, workspace tools, scripted/Ollama providers
- Trusted verification: acceptance criteria or registered graders; open-ended tasks stay unverifiable
- Export without overwrite; nested artifact paths; exclusive mission directories
- Process isolation for mutating/expensive tools; workspace closed after termination
- Bounded evidence-preserving model context (full evidence remains private)
- Deterministic tool filtering by policy, workspace, and write permission
- Competence v1 dataset, held-out financial fixture, independent graders, `evals/run_benchmark.py`

## Tested

Deterministic pytest, security regressions, scripted JSONL, independent graders. Live Ollama qualification is separate (`evals/run_benchmark.py`, `tests/live`). Scripted financial-analysis is a runtime-path test, not a competence score.

## Blocked

- `python_execute`: no approved isolated worker. Docker may be present; isolation is not claimed.
- Browser and visual modalities
- Cloud inference

## Known limitations

- Not a computer-use agent
- Live competence is measured independently; runtime `verified` is not a model self-score
- Small local models may still fail multi-tool financial missions
- License pending owner approval
- No durable checkpoints
- Hosted GitHub Actions not run for this sprint unless authorized

## Next sprint

Sprint 3 — Browser Execution (Playwright), only after Sprint 2.1 competence evidence exists. Do not start from deterministic tests alone.
