# Evaluation strategy

Sprint 3.1 keeps Sprint 3 suites. Independent grading is **competence-v1-r4** (browser evidence required on browser tasks; hybrid downloads must exist on disk). Sprint 3 results remain **competence-v1-r3** in `evals/results/sprint-03-*` and are not rewritten. Protocols are selected explicitly (`json_v1`, `json_v2`, `ollama_tools`). Trajectories use execution events; unmeasured metrics stay unknown. Qualification runs do not attach runtime acceptance, so false-positive `verified` is not a meaningful score. Do not merge passing tasks across runs into one suite score.

## Suites

| Suite | Path | Measures |
| --- | --- | --- |
| Deterministic pytest | `tests/unit`, `tests/integration` | Contracts, graph, tools |
| Security | `tests/security` | Auth, paths, export overwrite, privacy |
| Adversarial verification | `tests/eval/test_adversarial_verification.py` | False-positive verified outcomes |
| Scripted agent | `evals/cases/agent-scripted.jsonl` | Planner loop with trusted acceptance |
| Scripted programmatic | `evals/cases/programmatic.jsonl` | File/CSV/JSON/PDF/artifact runtime paths |
| Competence v1 (dev) | `evals/competence/v1/dev.jsonl` | ~20 independently graded tasks |
| Held-out | `evals/competence/v1/heldout.jsonl` | Different financial values and simple tasks |
| Live financial | `evals/cases/financial-dev.jsonl` | Independent financial grader |
| Unavailable capability | `evals/competence/v1/unavailable.jsonl` | Finish disposition without browser launch |
| Browser live | `evals/competence/v1/browser.jsonl` | Chromium fixture missions + hybrid finance |
| Benchmark runner | `evals/run_benchmark.py` | Explicit model, subset, timeout, seed |
| Live Ollama pytest | `tests/live/` | Optional `--run-live-ollama` |

Scripted passes are **not** intelligence claims. Live scores apply only to the listed model digest.

## Independent grading

Graders live in `evals/graders.py`. They use exact match, numeric tolerance (not substring), JSON/schema/artifact inspection, and task predicates. Expected keys are loaded by the runner, never placed in the model prompt.

The scripted financial case remains a runtime-path test (`runtime_path: true`). The same general planner and tool registry are used for live financial runs.

## Rules

- Do not download GAIA or OSWorld.
- Do not hardcode benchmark answers into runtime prompts.
- Do not tune on held-out labels.
- If Ollama is missing a model, report infrastructure blocked.
- Do not classify infrastructure failure as agent incompetence.
