<p align="center">
  <img src="docs/assets/virtual-insanity-logo.png" alt="Virtual Insanity" width="480" />
</p>

# Virtual Insanity

**Intelligence in motion.**

Virtual Insanity is a local-first hybrid agent execution project, developed in public. Its goal is to support three complementary modalities: programmatic tools, structured browser control and visual desktop interaction. The current implementation is a bounded LangGraph runtime with programmatic tools, opt-in fixture browser execution, and opt-in isolated visual desktop.

**Current milestone — Sprint 7 (18 December 2026, `0.6.0a1`):** Virtual Insanity now exposes a thin, locally installable restricted experimental Python SDK (`VirtualInsanity`) with runtime-enforced capability profiles (`restricted-preview` default, `experimental-visual` opt-in), workspace-bounded artifact retrieval, read-only privacy-safe telemetry, and CLI `--profile` parity. Restricted SDK qualification passed all required gates (`SPRINT_07_RESTRICTED_SDK_QUALIFIED`); full-engine graphical round-trip and complex multi-step GUI workflows remain disabled in the public SDK.

**Sprint 8B (22 December 2026):** Virtual Insanity scored **30% (6/20)** on the official Hugging Face Agents Course Unit 4 GAIA evaluation, the course's certification threshold. The agent ran fully local (`qwen3.6:35b` on Ollama, with a loopback-only SearXNG search provider), and the evaluated code is published in the [Space](https://huggingface.co/spaces/RaulMermans/virtual-insanity). Details are in the [Sprint 8B report](docs/sprints/sprint-08b-implementation-report.md).

<p align="center">
  <img src="docs/assets/hf-agents-course-certificate.webp" alt="Hugging Face Agents Course certificate of excellence, 22 December 2026" width="640" />
</p>

[SDK Guide](docs/SDK.md) · [Architecture](docs/ARCHITECTURE.md) · [Evaluation strategy](docs/evals/evaluation-strategy.md) · [Roadmap](docs/ROADMAP.md) · [Hugging Face snapshot](https://huggingface.co/RaulMermans/virtual-insanity)

## Problem

Agent demos often mix planning, tools, browsers, and screenshots in an unbounded loop. Virtual Insanity separates deterministic control (validation, policy, budgets, termination) from model-driven proposals.

## Execution modalities

| Modality | Intent | Current status |
| --- | --- | --- |
| `programmatic` | Allowlisted tools | Workspace file/CSV/JSON/PDF/artifact tools with trusted verification |
| `browser` | Playwright-structured interaction | Opt-in fixture Chromium; no user profile; no open internet |
| `visual` | Screen interpretation and desktop control | Opt-in isolated Xvfb worker; host desktop is not used |

`--dry-run` still executes the compiled smoke graph with no model and no side effects.

## Current status

**Bounded LangGraph hybrid agent with isolated workspaces, opt-in fixture browser, opt-in research retrieval, and opt-in isolated visual desktop; not general computer-use.**

Implemented:

- Typed mission contracts, fail-closed policy, local JSONL traces
- Dry-run smoke graph and live agent graph
- `vi-agent` CLI (`doctor`, dry-run, live `--provider` / `--model`)
- Scripted provider (tests) and local Ollama provider
- Calculator, synthetic lookup, text transform, synthetic task inspect
- Workspace file tools; `python_execute` blocked
- Trusted verification oracles; process-isolated mutating tools; independent graders
- Opt-in browser tools (`--enable-browser --browser-fixture`); default missions stay programmatic
- Opt-in Research Gateway (`--enable-research`); Wikipedia search by default
- Opt-in visual tools (`--enable-visual`, `--visual-only`); Docker worker, not the host GUI
- Typed routing decisions and a three-switch ceiling; `allowed_modalities` limits execution, while `adaptive_routing` keeps enabled modalities optional unless listed in `required_capabilities`
- Restricted experimental Python SDK (`0.6.0a1`, `VirtualInsanity`, `restricted-preview` / `experimental-visual`, `vi-agent run --profile`, workspace-bounded `read_artifact()`, privacy-safe `telemetry()`) — see [docs/SDK.md](docs/SDK.md)
- Interactive live sessions with approvals, steering, and takeover: `create_live_session`, `vi-agent live`, and a loopback bridge (`vi-agent live-serve`). Tested offline with an in-memory desktop only

Not implemented: unrestricted browser internet, host desktop control, cloud inference, OSWorld, FastAPI, MCP, Reeprov ingestion, durable checkpoints.

See [docs/STATUS.md](docs/STATUS.md).

## Execution architecture

```mermaid
flowchart LR
    A["Mission + explicit workspace"] --> B["LangGraph runtime"]
    B --> C["Model proposal"]
    C --> D{"Routing / policy / budget"}
    D -->|admitted| E["Allowlisted programmatic, browser, or visual tool"]
    E --> B
    D -->|blocked or complete| F["Bounded outcome"]
    B -.-> G["Local JSONL trace"]
```

The model proposes actions; deterministic controls decide whether they can run. Browser tools require `--enable-browser` and a synthetic fixture root. Visual tools use an isolated worker. The new routing decision is derived from the trusted tool registry; the model cannot grant itself access. See the [Sprint 6 report](docs/sprints/sprint-06-implementation-report.md) for selective live evidence and limitations.

For adaptive missions, `--adaptive-routing` makes enabled modalities optional; `--require-capability browser` or `--require-capability visual` makes a modality mandatory. Repeat `--allow-modality programmatic|browser|visual` to limit the tool set. `--lazy-sessions` defers optional browser and desktop startup until a tool is selected. Visual-only missions remain visual-only.

## Installation

Requires Python 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/RaulMermans/virtual-insanity.git
cd virtual-insanity
uv sync --locked --group dev
uv run playwright install chromium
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

Fixture browser example (synthetic site only):

```bash
uv run vi-agent run "Open the site metrics page and finish with the active site code only." \
  --provider ollama \
  --model qwen3-coder:30b \
  --protocol ollama_tools \
  --enable-browser \
  --browser-fixture evals/fixtures/browser/site \
  --timeout 180 \
  --max-steps 16 \
  --json
```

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
8. GAIA requalification and Hugging Face certification (blocked; no official score)
9. Interactive live agent (offline)
10. SDK, CLI, and bridge for live sessions (offline)
10.1 Execution architecture and hardware campaign (offline)
11. Hardware qualification and backend choice (next)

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

Virtual Insanity is open source under the [Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for attribution.

The license does not cover the Hugging Face course certificate image in `docs/assets/`, or trademark rights in the project name and logo. Models, Chromium, Ollama, and SearXNG are not bundled and have their own licenses.

- GitHub: https://github.com/RaulMermans/virtual-insanity
- Hugging Face snapshot: https://huggingface.co/RaulMermans/virtual-insanity
