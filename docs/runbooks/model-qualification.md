# Model qualification runbook

Local Ollama only. Never download models here. Never enable cloud inference.

## List what is already installed

```bash
curl -sS http://127.0.0.1:11434/api/tags
```

Do not pull tags. If a candidate is missing, record `infrastructure: blocked`.

## Small subset first

```bash
VI_DATA_DIR=/tmp/vi-qualify uv run python evals/run_benchmark.py \
  --model qwen3-coder:30b \
  --protocol ollama_tools \
  --suite dev \
  --task-id arith-product --task-id lookup-oslo --task-id unsupported-browser \
  --timeout-seconds 90 \
  --out evals/results/subset.json
```

Expand only if basic tool-then-finish works.

## Full competence suite

```bash
VI_DATA_DIR=/tmp/vi-qualify uv run python evals/run_benchmark.py \
  --model qwen3-coder:30b \
  --protocol ollama_tools \
  --suite all \
  --timeout-seconds 180 \
  --out evals/results/sprint-02.2.json
```

Run models **sequentially**. `--suite all` includes development tasks, held-out tasks, and the live financial mission.

## How grading works

- The agent does **not** receive expected answers.
- Runtime `verification_status=verified` requires a trusted caller oracle (tests/evals with `acceptance`).
- Live competence uses independent graders in `evals/graders.py`.
- Scripted `financial-analysis` in `programmatic.jsonl` is a **runtime-path** test, not a competence claim.

## Interpreting results

| Signal | Meaning |
| --- | --- |
| independently_graded_success_rate | Competence |
| verification=verified on live runs without acceptance | False-positive risk (should be ~0) |
| infrastructure blocked | Not a competence fail |
| token_consumption_known=false | Do not claim strict token totals |

Default-model recommendations must cite these measurements, not parameter count.
