# Evaluations

Sprint 0 records **runtime smoke fixtures**.

Sprint 1 adds **scripted agent fixtures** in `cases/agent-scripted.jsonl`. Sprint 2 adds `cases/programmatic.jsonl` and `run_programmatic.py`. Those cases use `ScriptedProvider`. Passing them does not mean a live model is competent.

Live Ollama qualification lives in `tests/live/` and `evals/qualify.py`, skipped unless `--run-live-ollama` or an explicit qualify command.

Do not download GAIA or OSWorld here. Do not hardcode benchmark answers.
