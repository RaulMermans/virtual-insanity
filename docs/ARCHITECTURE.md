# Architecture

## Current (Sprint 5; Sprint 5.1 experiment in progress)

```mermaid
flowchart TD
    A[CLI / library] --> B[MissionRequest]
    B --> C{dry_run?}
    C -->|yes| D[Smoke StateGraph]
    D --> D1[initialize]
    D1 --> D2[smoke]
    D2 --> D3[finalize]
    C -->|no| W[Workspace init]
    W --> E[Agent StateGraph]
    E --> E0[capability check]
    E0 --> E1[initialize]
    E1 -->|plan_execute| P[plan]
    P --> E2[reason]
    E1 -->|react| E2[reason]
    E2 -->|tool| E3[authorize]
    E2 -->|finish| E6[verify]
    E2 -->|invalid| E7[recover]
    E3 -->|allow| E4[execute]
    E3 -->|deny| E7
    E4 --> E5[observe]
    E5 --> E6
    E6 -->|continue| E2
    E6 -->|no progress, bounded| P
    E6 -->|terminal| E8[finalize]
    E7 -->|retry| E2
    E7 -->|exhausted| E8
    E --> H[Local JSONL sink]
```

Dry-run remains the Sprint 0 smoke path. Live runs require an explicit provider (`scripted` or `ollama`). Default execution is ReAct. `plan_execute` is explicit (`VI_EXECUTION_STRATEGY` / `--execution-strategy`). Browser tools are listed only when the mission enables them and isolation is ready. Research tools are listed only when `--enable-research` (or `enable_research`) is set. The model proposes structured actions; it does not invoke tools. Plans cannot grant permissions or change budgets.

## Target

Programmatic + bounded fixture browser + opt-in Research Gateway + opt-in isolated visual desktop are implemented. This is not general computer-use or OSWorld. Chromium is still fixture-only. Visual never uses the host display.

## Modules

| Module | Role now |
| --- | --- |
| `core/contracts.py` | Pydantic I/O including verification and artifacts |
| `core/state.py` | Graph TypedDict |
| `core/graph.py` | Smoke graph and `run_mission` dispatch |
| `core/agent.py` | Bounded agent `StateGraph` (optional `plan` node) |
| `core/plan.py` | `MissionPlan` contract and structural subgoal checks |
| `core/progress.py` | Generic stall / oscillation signals |
| `core/verification.py` | Trusted oracles; never model self-score |
| `core/context.py` | Bounded evidence-preserving model context |
| `core/limits.py` | Monotonic deadlines from intake |
| `workspace.py` | Per-mission isolation and manifests |
| `config.py` / `privacy.py` | `VI_*` settings; telemetry restrictions |
| `execution/policy.py` | Authorization from one effective policy + registry |
| `tools/registry.py` | Allowlisted programmatic, browser, and visual tools |
| `browser/` | Isolated Chromium session and DOM tools |
| `desktop/` | Isolated Xvfb worker, grounding, desktop tools |
| `sandbox.py` | Readiness probe only; `python_execute` blocked |
| `models/` | Scripted and local Ollama providers |
| `observability/` | Local JSONL events |
| `cli.py` | `vi-agent doctor` / `run` |

## State ownership

LangGraph owns in-memory run state for a single process invocation. Checkpoints and durable recovery are **not** implemented. Artifacts live in the mission workspace, separate from traces.

## Contracts

`MissionRequest` / `MissionResult` remain the public surface. `succeeded` requires `verification_status=verified`. Verified requires a trusted acceptance object or registered grader supplied by the caller, plus grounded tool evidence. Artifact integrity is recorded separately and never implies objective correctness. Model-supplied permission labels cannot escalate authority. Open-ended missions complete as `unverifiable`.

## Model providers

| State | Meaning |
| --- | --- |
| configured | Provider name and model id are set |
| reachable | Local Ollama HTTP endpoint answered |
| operational | Configured model is present on that endpoint |

Cloud inference is disabled by default (`VI_ALLOW_CLOUD_INFERENCE=false`) and is not implemented. The runtime never falls back from Ollama to cloud. Ollama transport is loopback-only, without proxy inheritance or HTTP redirects.

## Tools

Sprint 1 tools remain: `calculator`, `dataset_lookup`, `text_transform`, `inspect_task_data`.

Sprint 2 tools: `workspace_list`, `file_read`, `pdf_extract`, `csv_inspect`, `csv_query`, `json_query`, `artifact_write`.

Sprint 3 browser tools (mission-enabled): `browser_navigate`, `browser_observe`, `browser_click`, `browser_extract`, `browser_back`, `browser_download`.

Sprint 4 research tools (mission-enabled): `web_search`, `web_fetch`, `web_download`. Search defaults to the Wikipedia MediaWiki API. Brave requires `VI_SEARCH_API_KEY`. Retrieval pins the resolved public IP, rejects credentialed and POST redirects, and counts HTTP hops separately from tool calls.

Sprint 4.1 attachment tools (workspace-gated): `excel_inspect`, `excel_read`, `excel_query`, `python_inspect`, `image_ask`, `audio_transcribe`. Specialized models only return observations. `python_execute` stays blocked.

Sprint 5 visual tools (mission-enabled): `desktop_observe`, `desktop_locate`, `desktop_click`, `desktop_type`, `desktop_key`, `desktop_scroll`. Mouse/keyboard require `desktop_interaction`. `--visual-only` hides programmatic writes and browser DOM.

Sprint 5.1 experiments remain inside the same visual adapter. `VI_DESKTOP_SCENE=1` asks the existing local vision model for a bounded, screenshot-bound scene. `VI_DESKTOP_GROUNDED_CLICKS=1` requires a current `desktop_locate` reference for model clicks and verifies that the screenshot has not changed before interaction. Deterministic coordinate clicks remain available outside that profile for the test harness. Scene interpretations are untrusted observations, and evaluator-only state never enters the model context. No new orchestrator or host display path is added.

`python_execute` is **not** registered.

CSV queries are structured filters/aggregations, not SQL. Tool cards expose the full compact input schema. Ollama may use JSON actions (`json_v1` / `json_v2`) or native tool calling (`ollama_tools`); native calls are translated to the same action contract and still pass authorization.

## Authorization

`policies/default.yaml` (also packaged at `virtual_insanity/resources/default.yaml`) is the default. `VI_POLICY_PATH` is the override for CLI and `run_mission`. Workspace writes need both policy permission and an explicit mission opt-in.

## Privacy boundary

Traces stay under `VI_DATA_DIR`. Default traces omit objectives, prompts, arguments, outputs, and personal paths. Secret-like strings in permitted fields are redacted.

## Integrations

Hugging Face Space shell exists under `spaces/` without hosted inference. GAIA scoring is a separate adapter (`virtual_insanity.gaia`), not a tool. Reeprov, IRIS, HALO Control, MCP, FastAPI: documented, not wired. See `docs/integrations/`.
