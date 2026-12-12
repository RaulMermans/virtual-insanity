# Architecture

## Current (Sprint 0)

```mermaid
flowchart LR
    A[CLI / library] --> B[MissionRequest]
    B --> C[LangGraph StateGraph]
    C --> D[initialize]
    D --> E[smoke]
    E --> F[finalize]
    F --> G[MissionResult]
    C --> H[Local JSONL sink]
```

A compiled LangGraph `StateGraph` runs three deterministic nodes. It does not call a model, browser, or network.

## Target

```mermaid
flowchart TD
    A[Mission Request] --> B[Input Validation]
    B --> C[Initialize Run State]
    C --> D[Agent Planning]
    D --> E[Execution Router]
    E --> F[Programmatic]
    E --> G[Browser]
    E --> H[Visual]
    F --> I[Observe]
    G --> I
    H --> I
    I --> J[Verify]
    J -->|continue| D
    J -->|success| K[Result]
    J -->|blocked or budget| L[Terminate]
```

Target components are not implemented.

## Modules

| Module | Role now |
| --- | --- |
| `core/contracts.py` | Pydantic I/O |
| `core/state.py` | Graph TypedDict |
| `core/graph.py` | Compiled graph and `run_mission` |
| `core/errors.py` | Fail-closed exceptions |
| `config.py` | Deployment settings (`VI_*`) |
| `execution/policy.py` | Authorization |
| `execution/base.py` | Adapter protocol; fail-closed impl |
| `observability/` | Trace schema and JSONL sink |
| `models/base.py` | Provider descriptor; no inference |
| `cli.py` | `vi-agent` |

## State ownership

LangGraph owns in-memory run state for a single process invocation. Checkpoints, artifacts, and traces are separate. Durable checkpoints, interrupts, and cross-process recovery are **not** implemented.

## Contracts

`MissionRequest` / `MissionResult` are the public mission surface. `ActionRequest` / `ActionResult` exist so future adapters share one authorization gate. Sprint 0 never executes an action.

## Model providers

Settings may record `VI_MODEL_PROVIDER` and `VI_MODEL_ID`. The descriptor reports `live_inference_supported=false`. No adapter is registered.

## Authorization

`policies/default.yaml` (and the embedded default) allow no modalities, no tools, no live runs, and no external side effects. Read-only is the default authority for later tools.

## Privacy boundary

Traces stay under `VI_DATA_DIR` or the platform data directory. LangChain/LangSmith tracing is forced off when settings load.

## Integrations

Hugging Face, Reeprov, IRIS, HALO Control, MCP, FastAPI: documented, not wired. See `docs/integrations/`.

Planned dependencies (not installed): Playwright, Chromium, Docker sandboxes, Ollama, LiteLLM, Hugging Face hubs, GAIA, OSWorld, Gradio, FastAPI, MCP, Reeprov.
