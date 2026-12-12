.PHONY: setup lint format typecheck test smoke check doctor

setup:
	uv sync --locked --group dev

lint:
	uv run ruff check .

format:
	uv run ruff format .

typecheck:
	uv run mypy src

test:
	uv run pytest -q

smoke:
	uv run vi-agent doctor
	uv run vi-agent run "Hello World" --dry-run

doctor:
	uv run python scripts/doctor.py

check: lint
	uv run ruff format --check .
	uv run mypy src
	uv run pytest -q
	uv run vi-agent doctor
	uv run vi-agent run "Hello World" --dry-run
