.PHONY: setup lint format typecheck test smoke live-smoke check doctor eval qualify eval-research stage-hf stage-hf-space push-github push-hf push-both

HF_REPO ?= RaulMermans/virtual-insanity
STAGE_DIR ?=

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

# Runs live sessions through the SDK and the loopback bridge, with an in-memory desktop.
# VI_LIVE_SMOKE_PROVIDER=ollama VI_MODEL_ID=<tag> uses local Ollama for the model checks.
live-smoke:
	uv run python scripts/live_smoke.py

doctor:
	uv run python scripts/doctor.py

eval:
	uv run python evals/run_programmatic.py

eval-browser:
	uv run python evals/run_benchmark.py --suite browser --protocol ollama_tools --model qwen3-coder:30b --timeout-seconds 240

qualify:
	uv run python evals/run_benchmark.py --suite dev --protocol json_v2 --timeout-seconds 180

eval-research:
	uv run python evals/run_research.py

eval-multimodal:
	uv run python evals/run_multimodal.py

eval-visual:
	uv run python evals/run_visual.py --stage all --build-image

stage-hf:
	uv run python scripts/stage-hf-release.py --dest $(or $(STAGE_DIR),/tmp/vi-hf-stage)

stage-hf-space:
	uv run python scripts/stage-hf-space.py --dest $(or $(STAGE_DIR),/tmp/vi-hf-space)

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
	@echo "A model repository is not a Space. Use a reviewed Space package from make stage-hf-space after owner approval."
	@test -n "$(STAGE_DIR)" || (echo "Refusing to upload the working tree. Set STAGE_DIR to a git-archive staging path." && exit 1)
	hf upload $(HF_REPO) $(STAGE_DIR) --repo-type model \
		--commit-message "Sync $(shell git rev-parse --short HEAD) from GitHub"

push-both: push-github push-hf
