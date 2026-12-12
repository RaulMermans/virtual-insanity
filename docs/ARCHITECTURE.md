# Architecture

## Current (Sprint 1)

```mermaid
flowchart TD
    A[CLI / library] --> B[MissionRequest]
    B --> C{dry_run?}
    C -->|yes| D[Smoke StateGraph]
    D --> D1[initialize]
    D1 --> D2[smoke]
    D2 --> D3[finalize]
    C -->|no| E[Agent StateGraph]
    E --> E1[initialize]
    E1 --> E2[reason]
    E2 -->|tool| E3[authorize]
    E2 -->|finish| E6[verify]
    E2 -->|invalid| E7[recover]
    E3 -->|allow| E4[execute]
    E3 -->|deny| E7
    E4 --> E5[observe]
    E5 --> E6
    E6 -->|continue| E2
    E6 -->|terminal| E8[finalize]
    E7 -->|retry| E2
    E7 -->|exhausted| E8
    E --> H[Local JSONL sink]
```

Dry-run remains the Sprint 0 smoke path. Live runs require an explicit provider (`scripted` or `ollama`). The model proposes structured actions; it does not invoke tools.

## Target

Unchanged: programmatic, browser, and visual modalities with hybrid routing. Browser and visual adapters are **not** implemented.

## Modules

| Module | Role now |
| --- | --- |
| `core/contracts.py` | Pydantic I/O including model/tool/token budgets |
| `core/state.py` | Graph TypedDict |
| `core/graph.py` | Smoke graph and `run_mission` dispatch |
| `core/agent.py` | Bounded agent `StateGraph` |
| `core/limits.py` | Monotonic deadlines |
| `config.py` / `privacy.py` | `VI_*` settings; telemetry restrictions |
| `execution/policy.py` | Authorization from policy + registry |
| `tools/registry.py` | Four read-only programmatic tools |
| `models/` | Scripted and local Ollama providers |
| `observability/` | Extended local JSONL events |
| `cli.py` | `vi-agent doctor` / `run` |

## State ownership

LangGraph owns in-memory run state for a single process invocation. Checkpoints, artifacts, and durable recovery are **not** implemented.

## Contracts

`MissionRequest` / `MissionResult` remain the public surface. `ActionRequest` is built from the trusted tool registry. Model-supplied permission labels cannot escalate authority.

## Model providers

| State | Meaning |
| --- | --- |
| configured | Provider name and model id are set |
| reachable | Local Ollama HTTP endpoint answered |
| operational | Configured model is present on that endpoint |

Cloud inference is disabled by default (`VI_ALLOW_CLOUD_INFERENCE=false`) and is not implemented. The runtime never falls back from Ollama to cloud.

## Tools

Allowlisted, read-only, programmatic: `calculator`, `dataset_lookup`, `text_transform`, `inspect_task_data`. No eval/exec/subprocess/shell/filesystem.

## Authorization

`policies/default.yaml` allows non-dry-run for those four tools only. Browser, visual, write, and external side effects stay blocked.

## Privacy boundary

Traces stay under `VI_DATA_DIR` or the platform data directory. LangChain/LangSmith tracing is forced off at settings load, CLI entry, and `run_mission`. Default traces omit objectives, prompts, arguments, and outputs.

## Integrations

Hugging Face, Reeprov, IRIS, HALO Control, MCP, FastAPI: documented, not wired. See `docs/integrations/`.
