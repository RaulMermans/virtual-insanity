# AGENTS.md

Canonical operating constitution for coding agents working on Virtual Insanity.

## Mission

Virtual Insanity is an independent, local-first Hybrid Computer Use Engine. It will eventually select, combine, and verify three execution modalities: programmatic, browser, and visual. It must work standalone. IRIS, Reeprov, and HALO Control are optional future consumers or collaborators, not runtime dependencies.

## Inspect first

Before changing code, read the relevant files in `docs/` (`STATUS.md`, `ARCHITECTURE.md`, and the current sprint docs) and the existing implementation under `src/virtual_insanity/`. Do not invent modules that already exist. Do not expand architecture without a documented need.

## Repository map

| Path | Responsibility |
| --- | --- |
| `src/virtual_insanity/core/` | Contracts, errors, LangGraph state and graph |
| `src/virtual_insanity/execution/` | Authorization policy and adapter boundary |
| `src/virtual_insanity/observability/` | Local trace events and JSONL sink |
| `src/virtual_insanity/models/` | Provider contract: scripted + local Ollama |
| `src/virtual_insanity/tools/` | Allowlisted programmatic tools |
| `src/virtual_insanity/workspace.py` | Per-mission isolation |
| `src/virtual_insanity/core/verification.py` | Independent mission checks |
| `src/virtual_insanity/cli.py` | `vi-agent` |
| `policies/` | Version-controlled defaults |
| `tests/` | Unit, integration, security |
| `evals/` | Synthetic fixtures, not intelligence scores |
| `docs/adr/` | Architecture decisions |

## Architecture boundaries

LangGraph owns orchestration. Dry-run uses the smoke `StateGraph`. Live runs use the agent `StateGraph`. Do not replace either with a custom loop. Do not add smolagents, CrewAI, AutoGen, or a second orchestrator. Never silently fall back from local to cloud inference.

Deterministic code owns validation, authorization, budgets, state transitions, and termination.

> Models propose actions. The runtime validates and authorizes them.
>
> A nonempty model answer is not a verified success. Artifact checksums and unrelated tool values are not a verified success. `python_execute` stays unavailable until process isolation is tested. Do not use AGPL PDF libraries in this Apache-pending tree.

## Coding conventions

- Python 3.12, package `virtual_insanity`, CLI `vi-agent`.
- Manage dependencies with `uv`. Commit `uv.lock`. Playwright is present for the fixture browser modality. Do not add FastAPI, MCP, GAIA, or OSWorld until a capability needs them. Talk to Ollama over local HTTP; do not add an Ollama SDK for that.
- Pydantic at external boundaries. TypedDict (or equivalent) inside the graph.
- Fail closed. Unsupported actions raise. Trace storage failures raise.
- Tests assert behavior, not mock call counts.
- Live validation of implemented paths. Mocks are for unavailable systems, not for the smoke graph.

## Security and privacy

- Local traces only. No phone-home. No LangSmith by default.
- Do not log objectives, prompts, tool arguments, credentials, screenshots, or document contents in default traces.
- Runtime data lives outside the repo (`VI_DATA_DIR` or the platform data directory).
- Never import, copy, or expose IRIS private code or data.
- Do not publish packages, create remotes, or push without explicit owner authorization. When the owner asks to push, publish GitHub and Hugging Face together (`make push-both`).

## Documentation

Update `docs/STATUS.md` when capability reality changes. Update ADRs when a decision changes. Keep `AGENTS.md` short; put depth in `docs/`. Change this file only when a validated, reusable engineering lesson justifies it.

## Sprint reporting

Each sprint must leave a plan and an implementation report under `docs/sprints/` with actual command evidence. Do not mark PASS without running the check.

## When architecture may expand

Add a module, modality, or dependency only when:

1. An implemented capability requires it.
2. Tests can fail for a real behavior.
3. `STATUS.md` and an ADR (if the decision is durable) are updated.

## Forbidden

- Fabricated benchmarks, badges, or hosted CI claims.
- Silent exception handling around traces, auth, or I/O.
- Executing arbitrary shell, Python, browser, or desktop actions.
- Weakening lint, types, tests, or security to obtain a green run.
- Committing `.env`, traces, checkpoints, or personal data.
