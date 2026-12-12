# Model qualification

Do not download models. List local Ollama tags, pick a small subset, run the same independently graded missions.

```bash
curl -sS http://127.0.0.1:11434/api/tags
uv run python evals/qualify.py hf-qwen3-0.6b-bf16:50968a4 qwen3.5:4b
uv run pytest tests/live --run-live-ollama
```

## Rules

- Scripted evals are runtime tests, not competence.
- `succeeded` without `verification_status=verified` is not a pass.
- A live run that finishes with the wrong number is a model failure, not an infrastructure pass.
- Skip 30B+ models unless a separate budget is approved.
- Record model name, digest if listed, dataset (`evals/cases/programmatic.jsonl` version in git), and environment.
