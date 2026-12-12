# Contributing

Virtual Insanity is pre-alpha. Useful contributions keep the runtime small, local-first, and fail-closed.

## Setup

```bash
uv sync --locked --group dev
uv run pytest -q
uv run vi-agent doctor
```

Optional: `pre-commit install` (not installed by the project automatically).

## Rules

1. Read `AGENTS.md`, `docs/STATUS.md`, and the code you will touch.
2. Do not add orchestration frameworks or unused dependencies.
3. Implemented behavior needs tests. Do not mock the smoke graph.
4. Do not commit `.env`, traces, screenshots, or personal data.
5. Update `docs/STATUS.md` when you change what actually works.
6. Do not claim GAIA/OSWorld scores or hosted CI results you did not produce.

Pull requests should describe validation commands actually run.
