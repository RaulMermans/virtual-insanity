# Evaluations

Scripted JSONL (`cases/`) measures **runtime paths** with `ScriptedProvider`. Passing them is not model competence.

Competence v1 lives in `competence/v1/` (dev + held-out). Independent graders are `graders.py`. Live runs use `run_benchmark.py`.

The `financial-analysis` row in `cases/programmatic.jsonl` is a runtime-path fixture with predetermined tool steps. Live financial grading uses `cases/financial-dev.jsonl` plus `graders.grade_financial`.

Do not download GAIA or OSWorld. Do not put expected answers in model prompts.
