# Local development

## Prerequisites

Python 3.12, uv, optional gitleaks.

```bash
uv sync --locked --group dev
cp .env.example .env   # optional; do not set VI_DATA_DIR unless you need an override
uv run vi-agent doctor
```

Runtime files go to `VI_DATA_DIR` or `~/.local/share/virtual-insanity` on Linux. Tests use temporary directories. `.env.example` does not assign `VI_DATA_DIR`, so a copy cannot redirect storage into the repo.

## Common commands

See the Makefile: `setup`, `lint`, `format`, `typecheck`, `test`, `smoke`, `check`.

Live strategy is explicit: `VI_EXECUTION_STRATEGY=react` (default) or `plan_execute` (`vi-agent run --execution-strategy`). Benchmark flags: `--conversation-continuity` and `--progress-recovery`. Do not enable cloud inference.

Visual desktop: see [visual-desktop.md](visual-desktop.md). Default missions stay programmatic.

## Tracing

JSONL files: `$VI_DATA_DIR/traces/<run_id>.jsonl`. Delete the directory to clear history. Do not copy traces into git or issues.

## Pre-commit

Config is in `.pre-commit-config.yaml`. The project does not install hooks globally.
