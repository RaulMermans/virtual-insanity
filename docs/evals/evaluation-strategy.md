# Evaluation strategy

Sprint 4 keeps Sprint 3 / 3.1 / 3.2 suites unchanged. Independent grading is **competence-v1-r4**. Research missions are `evals/competence/v1/research.jsonl`. Official course GAIA runs use `evals/run_gaia.py` and private manifests under the data directory. Do not search for GAIA keys. Do not rewrite historical result files.

## Suites

| Suite | Path | Measures |
| --- | --- | --- |
| Deterministic pytest | `tests/unit`, `tests/integration` | Contracts, graph, tools |
| Security | `tests/security` | Auth, paths, export overwrite, privacy |
| Adversarial verification | `tests/eval/test_adversarial_verification.py` | False-positive verified outcomes |
| Scripted agent | `evals/cases/agent-scripted.jsonl` | Planner loop with trusted acceptance |
| Scripted programmatic | `evals/cases/programmatic.jsonl` | File/CSV/JSON/PDF/artifact runtime paths |
| Scripted live session | `evals/cases/live-scripted.jsonl` (`evals/run_live_scripted.py`) | Autonomy modes, approvals, takeover, fast path, and refusal of injected actions, through the SDK |
| Competence v1 (dev) | `evals/competence/v1/dev.jsonl` | ~20 independently graded tasks |
| Held-out | `evals/competence/v1/heldout.jsonl` | Different financial values and simple tasks |
| Live financial | `evals/cases/financial-dev.jsonl` | Independent financial grader |
| Unavailable capability | `evals/competence/v1/unavailable.jsonl` | Finish disposition without browser launch |
| Browser live | `evals/competence/v1/browser.jsonl` | Chromium fixture missions + hybrid finance |
| Hybrid v1 | `evals/hybrid/v1/cases.jsonl` | 15 mixed and single-modality missions; selective results only so far |
| Research live | `evals/competence/v1/research.jsonl` | Public Wikipedia/IETF retrieval |
| Visual desktop | `evals/cases/desktop.jsonl` | Isolated GUI missions; visual-only profile |
| Course GAIA | `evals/run_gaia.py` | Official 20-question adapter; no auto-submit |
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
- For hybrid v1, record which of programmatic-only, browser-only, visual-only, and adaptive configurations are applicable before comparing rates. Preserve selective reruns as separate files. The hybrid GUI grader checks actual isolated application state and tool order; tool transitions alone do not pass.
