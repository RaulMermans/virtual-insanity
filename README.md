# Virtual Insanity

**Intelligence in motion.**

Virtual Insanity is a local-first, open-source Hybrid Computer Use Engine. It is being built so AI agents can operate digital environments through three complementary modalities: programmatic tools, structured browser control, and visual desktop interaction.

This repository is **not** a finished computer-use agent. Sprint 0 establishes packaging, contracts, a compiled LangGraph smoke path, local traces, and engineering standards.

## Problem

Agent demos often mix planning, tools, browsers, and screenshots in an unbounded loop. That makes execution hard to authorize, evaluate, or run privately. Virtual Insanity separates deterministic control (validation, policy, budgets, termination) from future model-driven proposals, and treats execution modality as an explicit, switchable concern.

## Execution modalities

| Modality | Intent | Sprint 0 |
| --- | --- | --- |
| `programmatic` | APIs, Python, controlled CLI | Identifier only; adapter not implemented |
| `browser` | Playwright-structured interaction | Identifier only; adapter not implemented |
| `visual` | Screen interpretation and desktop control | Identifier only; adapter not implemented |

Dry-run execution uses a real compiled LangGraph graph and performs no external side effects.

## Current status

**Project foundations established; deterministic runtime smoke path validated.**

Implemented:

- Typed mission contracts and fail-closed execution policy
- Compiled LangGraph initialize → smoke → finalize path
- `vi-agent` CLI (`doctor`, dry-run `run`)
- Local JSONL traces without objectives or secrets
- Tests, Ruff, Mypy, pre-commit config, GitHub Actions workflow

Not implemented: live model inference, browser/desktop control, GAIA/OSWorld, FastAPI, MCP, Reeprov ingestion, durable checkpoints.

See [docs/STATUS.md](docs/STATUS.md).

## Target architecture

```mermaid
flowchart TD
    A[Mission Request] --> B[Input Validation]
    B --> C[Initialize Run State]
    C --> D[Agent Planning]
    D --> E[Execution Router]
    E --> F[Programmatic Execution]
    E --> G[Browser Execution]
    E --> H[Visual Execution]
    F --> I[Observe Result]
    G --> I
    H --> I
    I --> J[Verification]
    J -->|Continue or recover| D
    J -->|Success| K[Mission Result]
    J -->|Budget exhausted or blocked| L[Controlled Termination]
```

Sprint 0 implements only:

```mermaid
flowchart LR
    A[CLI] --> B[Validate Mission]
    B --> C[Initialize State]
    C --> D[LangGraph Smoke Node]
    D --> E[Validate Result]
    E --> F[Mission Result]
    D --> G[Local Trace Sink]
```

## Installation

Requires Python 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/RaulMermans/virtual-insanity.git
cd virtual-insanity
uv sync --locked --group dev
```

No API keys are required for the smoke path.

## Quickstart (verified locally)

```bash
uv run vi-agent --help
uv run vi-agent --version
uv run vi-agent doctor
uv run vi-agent run "Hello World" --dry-run
```

Live (non-dry-run) execution is intentionally rejected until an adapter exists.

Programmatic equivalent: `examples/hello_mission.py`.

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

Do not install Git hooks globally unless you choose to run `pre-commit install`.

## Privacy

- Telemetry is local JSONL under the platform data directory or `VI_DATA_DIR`.
- External tracing (including LangSmith) is disabled by default.
- There is no phone-home path in the smoke runtime.
- Default traces omit objectives, prompts, tool arguments, credentials, and screenshots.
- Runtime files are gitignored. Retention is manual; delete the data directory when finished.

Limits: a process on your machine can still read local traces. Publication of eval artifacts is a future, explicit action.

## Roadmap (provisional)

0. Project foundations (this sprint)
1. Agent core
2. Programmatic execution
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
