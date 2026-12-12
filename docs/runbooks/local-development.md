# Local development

## Prerequisites

Python 3.12, uv, optional gitleaks.

```bash
uv sync --locked --group dev
cp .env.example .env   # optional; smoke needs no secrets
uv run vi-agent doctor
```

Runtime files go to `VI_DATA_DIR` or `~/.local/share/virtual-insanity` on Linux. Tests use temporary directories.

## Common commands

See the Makefile: `setup`, `lint`, `format`, `typecheck`, `test`, `smoke`, `check`.

## Tracing

JSONL files: `$VI_DATA_DIR/traces/<run_id>.jsonl`. Delete the directory to clear history. Do not copy traces into git or issues.

## Pre-commit

Config is in `.pre-commit-config.yaml`. The project does not install hooks globally.
