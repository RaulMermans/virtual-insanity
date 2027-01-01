# Architecture

## Current (Sprint 6 experimental routing on Sprint 5.1 baseline)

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

At authorization, `core/routing.py` validates a typed decision based on the trusted registry tool modality, capability manifest, required mission capabilities, and remaining tool calls. The decision records the requirement, reason, tool, evidence dependencies, prior modality, and fallback eligibility. Successful transitions are capped at three and repeated oscillation is denied. The trace records a reason code for each transition. This is a gate on the existing graph, not another planner.

`adaptive_routing=true` makes enabled browser, research, and visual capabilities optional unless they appear in `required_capabilities` or `execution_mode`. Legacy missions retain their prior evidence requirements. With `VI_LAZY_SESSIONS=1`, optional browser and desktop workers start at first authorized tool use. Required browser and visual sessions still initialize before model reasoning so their initial observations are present. Browser and desktop remain separate environments; no shared application session is implied.

`allowed_modalities` is an explicit mission allowlist. It can remove programmatic tools for a browser-only baseline or retain only visual tools; required modalities excluded by the allowlist fail intake validation. Availability, mission enablement, policy authorization, and whether a worker is already started remain separate state.

The CLI exposes `--adaptive-routing`, repeated `--allow-modality` and `--require-capability` options, and `--lazy-sessions`. Policy authority for required capabilities is checked before runtime probes. Optional availability probes avoid launching Chromium or Docker workers; the first selected tool starts its session under the authoritative mission deadline.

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
| `core/routing.py` | Typed modality decision and switch budget |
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
| `models/` | Scripted, HALO, and local Ollama providers |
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

### Which boundary each run used

HALO Control is the intended governed route for inference. On the EVO X3 it lists every model as text-only, with tool calling experimental or unset (checked 2026-12-31). It therefore cannot serve visual grounding today. Set `VI_MODEL_PROVIDER=halo` and `VI_HALO_TOKEN_FILE` to use it; a HALO refusal is an error and is never retried on Ollama (ADR 0018). It is not live yet: Virtual Insanity is not registered with HALO, so requests are refused. The Sprint 11 and 11.1 measurements call the local Ollama service directly. That is an evaluation route, not a decision to bypass HALO in production.

## Live session guards

`LiveSession` reacts to a model's behavior in bounded ways. None of them grants authority. Each is traced as `runtime.intervention`, and an unreadable reply also as a failed model call.

| Trigger | Reaction | Limit |
| --- | --- | --- |
| Success claimed after a low-risk action that changed nothing | The model is asked once to check | Once; never after a risky action |
| An action the operator already declined | Refused without asking again | After two declines, until the operator gives new guidance. The session ends if the model keeps proposing it |
| A reply that cannot be read | The model is asked again, with a JSON schema that its answer must match | The session ends at the third unusable reply in a row |
| A finish labelled `answer_produced` although the caller's screen checks pass on a fresh view | The label is corrected and the result is `verified` | Only with `expect_screen`; never for a refusal or a cancellation |

Lessons from the runs are kept by hand in `evals/computer_use/v3/lessons.json`. The runtime does not read that file; only the evaluation harness can show them to a model.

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
