# Virtual Insanity

**Intelligence in motion.**

Virtual Insanity is a local-first, open-source Hybrid Computer Use Engine. It is being built so AI agents can operate digital environments through three complementary modalities: programmatic tools, structured browser control, and visual desktop interaction.

This repository is **not** a computer-use agent. Sprint 2.1 hardens verification, workspaces, cancellation, and local model qualification on the same LangGraph programmatic runtime. Sandboxed Python execution is **not** implemented.

## Problem

Agent demos often mix planning, tools, browsers, and screenshots in an unbounded loop. Virtual Insanity separates deterministic control (validation, policy, budgets, termination) from model-driven proposals.

## Execution modalities

| Modality | Intent | Sprint 1 |
| --- | --- | --- |
| `programmatic` | Allowlisted tools | Synthetic tools plus workspace file/CSV/JSON/PDF/artifact tools |
| `browser` | Playwright-structured interaction | Identifier only; adapter not implemented |
| `visual` | Screen interpretation and desktop control | Identifier only; adapter not implemented |

`--dry-run` still executes the compiled smoke graph with no model and no side effects.

## Current status

**Bounded LangGraph programmatic agent with isolated workspaces; not a computer-use agent.**

Implemented:

- Typed mission contracts, fail-closed policy, local JSONL traces
- Dry-run smoke graph and live agent graph
- `vi-agent` CLI (`doctor`, dry-run, live `--provider` / `--model`)
- Scripted provider (tests) and local Ollama provider
- Calculator, synthetic lookup, text transform, synthetic task inspect
- Workspace file tools; `python_execute` blocked

Not implemented: browser/desktop control, cloud inference, GAIA/OSWorld, FastAPI, MCP, Reeprov ingestion, durable checkpoints.

See [docs/STATUS.md](docs/STATUS.md).

## Installation

Requires Python 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/RaulMermans/virtual-insanity.git
cd virtual-insanity
uv sync --locked --group dev
```

No API keys are required. Live local inference uses Ollama on `127.0.0.1` when you pass `--provider ollama`.

## Quickstart (verified locally)

```bash
uv run vi-agent --help
uv run vi-agent --version
uv run vi-agent doctor
uv run vi-agent run "Hello World" --dry-run
```

Live example (requires a listed local Ollama model; never falls back to cloud):

```bash
uv run vi-agent run "Calculate 17 times 34" \
  --provider ollama \
  --model hf-qwen3-0.6b-bf16:50968a4 \
  --json
```

Live runs without `--provider` are rejected.

Workspace example:

```bash
uv run vi-agent run "Analyse the supplied sales data" \
  --provider ollama \
  --model hf-qwen3-0.6b-bf16:50968a4 \
  --input ./examples/fixtures/sales.csv \
  --output-dir ./mission-output \
  --json
```

`--output-dir` is explicit workspace-write consent. It does not enable shell or host filesystem access.

Programmatic dry-run equivalent: `examples/hello_mission.py`.

## Development

```bash
make setup
make lint
make format
make typecheck
make test
make smoke
make check
```

Live Ollama qualification (optional; never downloads models):

```bash
uv run pytest tests/live --run-live-ollama
make qualify
```

See [docs/runbooks/model-qualification.md](docs/runbooks/model-qualification.md).

Do not install Git hooks globally unless you choose to run `pre-commit install`.

## Privacy

- Telemetry is local JSONL under the platform data directory or `VI_DATA_DIR`.
- Copying `.env.example` does not set `VI_DATA_DIR` into the repo.
- External tracing (including LangSmith) is disabled at CLI, settings, and `run_mission`.
- Default traces omit objectives, prompts, tool arguments, credentials, and screenshots.

## Roadmap (provisional)

0. Project foundations
1. Agent core
2. Programmatic execution
2.1 Agent reliability and model qualification (this sprint)
3. Browser execution
4. GAIA evaluation and Hugging Face release
5. Visual computer use
6. Adaptive hybrid routing
7. Integration and SDK

Details: [docs/ROADMAP.md](docs/ROADMAP.md).

## Documentation

- [Vision](docs/VISION.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Evaluation strategy](docs/evals/evaluation-strategy.md)
- [Threat model](docs/security/threat-model.md)
- [Privacy](docs/security/privacy.md)
- [Contributing](CONTRIBUTING.md)
- [Security](SECURITY.md)

## License

Apache 2.0 is **proposed** and **pending owner approval**. Until approval, the project is not published under that license. See `LICENSE`.

- GitHub: https://github.com/RaulMermans/virtual-insanity
- Hugging Face snapshot: https://huggingface.co/RaulMermans/virtual-insanity
