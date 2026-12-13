.PHONY: setup lint format typecheck test smoke check doctor eval qualify push-github push-hf push-both

HF_REPO ?= RaulMermans/virtual-insanity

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

eval:
	uv run python evals/run_programmatic.py

eval-browser:
	uv run python evals/run_benchmark.py --suite browser --protocol ollama_tools --model qwen3-coder:30b --timeout-seconds 240

qualify:
	uv run python evals/run_benchmark.py --suite dev --protocol json_v2 --timeout-seconds 180

check: lint
	uv run ruff format --check .
	uv run mypy src
	uv run pytest -q
	uv run vi-agent doctor
	uv run vi-agent run "Hello World" --dry-run
	uv run python evals/run_programmatic.py

push-github:
	git push origin HEAD

push-hf:
	hf upload $(HF_REPO) . --repo-type model \
		--exclude ".git/**" \
		--exclude ".venv/**" \
		--exclude ".env" \
		--exclude ".env.*" \
		--exclude ".cursor/**" \
		--exclude "**/__pycache__/**" \
		--exclude "**/.pytest_cache/**" \
		--exclude ".mypy_cache/**" \
		--exclude ".ruff_cache/**" \
		--exclude "traces/**" \
		--exclude "checkpoints/**" \
		--exclude "artifacts/**" \
		--commit-message "Sync $(shell git rev-parse --short HEAD) from GitHub"

push-both: push-github push-hf
