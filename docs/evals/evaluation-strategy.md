# Evaluation strategy

Sprint 1 evaluates **runtime and tool-loop correctness**, not general intelligence.

## Now

| Suite | Path | What it measures |
| --- | --- | --- |
| Smoke | `evals/cases/smoke.jsonl` | Dry-run graph still completes |
| Scripted agent | `evals/cases/agent-scripted.jsonl` | Tool selection, multi-step use, rejects, forbidden tools |
| Live Ollama | `tests/live/` with `--run-live-ollama` | One local model on a synthetic calculator task |

Scripted passes are **not** competence claims. Live results are recorded as a qualification of that model on that task.

## Later

| Layer | Purpose |
| --- | --- |
| GAIA | General agent assignment and public evidence |
| Browser suites | Playwright modality |
| OSWorld | Visual computer use |
| Held-out tasks | Regression without overfitting |
| Modality comparisons | Same task, different adapters |

## Rules

- Do not download GAIA or OSWorld in Sprint 1.
- Do not hardcode benchmark answers.
- Do not tune on held-out labels.
- Publish only reproduced script output.
- If local inference is unavailable, report the blocker instead of inventing a score.
