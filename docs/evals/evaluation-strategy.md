# Evaluation strategy

Sprint 2 evaluates **runtime correctness and workspace safety** separately from **model competence**.

## Now

| Suite | Path | What it measures |
| --- | --- | --- |
| Smoke | `evals/cases/smoke.jsonl` | Dry-run graph still completes |
| Scripted agent | `evals/cases/agent-scripted.jsonl` | Tool loop, rejects, forbidden tools |
| Programmatic | `evals/cases/programmatic.jsonl` | Files, CSV, JSON, PDF, artifacts, injection, limits |
| Runner | `evals/run_programmatic.py` | Task-level JSON results |
| Live Ollama | `tests/live/` and `evals/qualify.py` | Local models on independently graded missions |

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

- Do not download GAIA or OSWorld in Sprint 2.
- Do not hardcode benchmark answers.
- Do not tune on held-out labels.
- Publish only reproduced script output.
- If local inference is unavailable, report the blocker instead of inventing a score.
