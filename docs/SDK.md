# Virtual Insanity Python SDK (`0.6.0a1`)

> **Status:** Restricted Experimental Preview (`0.6.0a1`). Not production-stable. Do not represent restricted SDK qualification as full-engine computer-use competence.

The Virtual Insanity SDK provides a thin, synchronous, typed Python interface over the existing LangGraph hybrid execution engine, authorization boundary, workspace isolation, and local JSONL observability sink.

Importing `virtual_insanity` or constructing `VirtualInsanity(...)` never starts browsers, Docker containers, or model services.

## Local Installation

Build and install the local wheel inside a Python 3.12+ virtual environment:

```bash
uv build --wheel
pip install dist/virtual_insanity-0.6.0a1-py3-none-any.whl
```

Or install directly from a local checkout:

```bash
uv sync
```

## Runtime Prerequisites

- **Python:** `>=3.12`
- **Local Model Provider (Live Runs):** Local Ollama on `http://127.0.0.1:11434` with `qwen3-coder:30b` (protocol `ollama_tools`). Cloud inference is disabled and never used as a fallback.
- **Controlled Fixture Browser (Optional):** Playwright Chromium (`playwright install chromium`) plus an explicit synthetic `fixture_root` directory. Open-internet browsing is disabled.
- **Experimental Visual Desktop (Explicit Opt-In Only):** Docker with `virtual-insanity-desktop:s6.1` (`VI_DESKTOP_IMAGE=virtual-insanity-desktop:s6.1`) and local vision model `qwen2.5vl:7b` (`VI_VISION_MODEL=qwen2.5vl:7b`). Host X11 is never used.

## Quickstart

```python
from virtual_insanity import AnswerAcceptance, MissionRequest, VirtualInsanity

engine = VirtualInsanity(
    profile="restricted-preview",
    provider_name="ollama",
    model="qwen3-coder:30b",
    protocol="ollama_tools",
)

result = engine.run(
    MissionRequest(
        objective="Calculate the total 2024 revenue in the attached CSV.",
        dry_run=False,
        input_paths=["./evals/fixtures/heldout/sales.csv"],
        acceptance=AnswerAcceptance(number=350.0),
    )
)

print(result.status.value)               # succeeded
print(result.verification_status.value)  # verified
print(result.completion_authority.value) # runtime_owned | model_proposed
print(result.output.get("answer"))       # 350
```

## Capability Profiles

Profiles are enforced at both mission intake (`validate_request_for_profile`) and the authorization policy boundary (`intersect_policy_with_profile`). Callers cannot bypass profile bounds using conflicting request flags or custom policies.

| Capability | `restricted-preview` (default) | `experimental-visual` (opt-in) |
| --- | --- | --- |
| Authorized programmatic tools (`csv_query`, `json_query`, `pdf_extract`, `excel_*`, `calculator`, etc.) | Allowed | Disabled |
| Workspace artifact I/O (`artifact_write`, `artifacts()`, `read_artifact()`) | Allowed (writes require explicit `workspace_write=True` or `output_dir`) | Disabled |
| Controlled fixture browser (`enable_browser=True` + `fixture_root`) | Allowed | Disabled |
| Browser + programmatic hybrid workflows | Allowed | Disabled |
| Isolated Docker desktop observation & bounded graphical interactions (`visual_apps` / `visual_mission`) | Disabled | Allowed (experimental) |
| Multi-step desktop artifact round-trip (`desktop_transfer`) | Disabled | Disabled |
| Mixed visual + programmatic workflows | Disabled | Disabled |
| Research / open-internet retrieval | Disabled | Disabled |
| Autonomous runtime evaluator recovery | Disabled | Disabled |
| Arbitrary shell / Python execution (`python_execute`) / host FS / external side effects | Disabled | Disabled |

## Public API Reference

- **`VirtualInsanity(profile="restricted-preview", provider=..., provider_name=..., model=..., protocol=..., data_dir=..., policy_path=..., policy=..., trace_enabled=True)`**
  - `capabilities() -> CapabilityReport`: Inspect supported/disabled capabilities and `CapabilityManifest` without launching workers.
  - `validate(request) -> MissionRequest`: Validate a request against contract and active profile rules; raises typed errors on violations.
  - `run(request, *, dry_run=None) -> SDKMissionResult`: Execute an authorized mission (or return a structured `REJECTED`/`BLOCKED` result without running workers).
  - `artifacts(target) -> list[ArtifactRef]`: List authorized artifacts from the mission workspace manifest.
  - `read_artifact(target, artifact_id_or_path) -> ArtifactContent`: Read a workspace-bounded artifact with SHA-256 verification. Blocks symlinks, path traversal, and non-artifact files.
  - `telemetry(target, *, include_events=True) -> RunTelemetry`: Read privacy-safe execution telemetry derived exclusively from redacted local JSONL traces (`trace:<run_id>`). Never exposes raw prompts, objectives, screenshots, credentials, or tool arguments.
  - `list_runs(*, limit=50) -> list[str]`: List recent local run IDs.

## CLI Parity

`vi-agent run` enforces the exact same profiles via `--profile`:

```bash
vi-agent run "Smoke check" --dry-run --profile restricted-preview --json
```

## Examples

Runnable public-SDK examples are located in `examples/`:

1. `examples/sdk_01_programmatic_csv.py` — Programmatic CSV analysis
2. `examples/sdk_02_workspace_artifact.py` — Workspace artifact creation & retrieval
3. `examples/sdk_03_browser_extraction.py` — Controlled fixture browser extraction
4. `examples/sdk_04_browser_to_programmatic.py` — Browser-to-programmatic hybrid analysis
5. `examples/sdk_05_experimental_visual.py` — Opted-in bounded desktop interaction (`experimental-visual`)
6. `examples/sdk_06_trusted_verification.py` — Trusted runtime verification (`AnswerAcceptance`)
7. `examples/sdk_07_rejected_mission.py` — Unsupported mission rejection
8. `examples/sdk_08_failed_mission_consumer.py` — Consuming failed/blocked missions with recovery guidance

## Known Limitations

- Pre-release (`0.6.0a1`), synchronous interface only.
- Providing an `AnswerAcceptance` contract enables trusted runtime verification; it never guarantees that a model will succeed.
- Multi-step desktop artifact round-trips, unqualified visual+programmatic workflows, open-internet browsing, and `python_execute` remain disabled.
- Token counts depend on the local model provider reporting usage metadata.
