# Evaluations

Sprint 0 records **runtime smoke fixtures**.

Sprint 1 adds **scripted agent fixtures** in `cases/agent-scripted.jsonl`. Those cases use `ScriptedProvider`. Passing them does not mean a live model is competent.

Live Ollama qualification lives in `tests/live/` and is skipped unless `--run-live-ollama` or `VI_LIVE_OLLAMA=1`.

Do not download GAIA or OSWorld here. Do not hardcode benchmark answers.
