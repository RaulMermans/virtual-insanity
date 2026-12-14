# Evaluations

Scripted JSONL (`cases/`) measures **runtime paths** with `ScriptedProvider`. Passing them is not model competence.

Competence v1 lives in `competence/v1/` (dev + held-out + fresh + browser + unavailable). Graders are `competence-v1-r4` plus `hybrid_financial`. Sprint 3 recorded files stay r3. Live runs use `run_benchmark.py --protocol json_v1|json_v2|ollama_tools`. Opt-in `--diagnostics-dir` writes local JSON only (gitignored; no chain-of-thought). Browser missions require Chromium and `--enable-browser` via the case file.

The `financial-analysis` row in `cases/programmatic.jsonl` is a runtime-path fixture with predetermined tool steps. Live financial grading uses `cases/financial-dev.jsonl` plus `graders.grade_financial`.

Do not download GAIA or OSWorld. Do not put expected answers in model prompts.
