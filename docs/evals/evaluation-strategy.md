# Evaluation strategy

Sprint 0 evaluates **runtime correctness**, not intelligence.

## Now

Synthetic fixtures in `evals/cases/smoke.jsonl` must complete dry-run with status `dry_run_completed`.

## Later

| Layer | Purpose |
| --- | --- |
| GAIA | General agent assignment and public evidence |
| Browser suites | Playwright modality |
| OSWorld | Visual computer use |
| Held-out tasks | Regression without overfitting |
| Modality comparisons | Same task, different adapters |

Metrics to record when those layers exist: success rate, latency, cost, tool-call accuracy, recovery rate, safety violations.

## Rules

- Do not download GAIA or OSWorld in Sprint 0.
- Do not hardcode benchmark answers.
- Do not tune on held-out labels.
- Publish only reproduced script output.
