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

## Live Sessions

`run()` starts a mission and waits for it. A live session runs in the background while an operator watches, steers, approves, or takes over. It uses its own LangGraph graph ([ADR 0015](adr/0015-interactive-live-agent.md)); missions are unaffected.

```python
from virtual_insanity import LiveEventType, VirtualInsanity
from virtual_insanity.desktop.fake_host import demo_desktop

engine = VirtualInsanity(provider_name="ollama", model="qwen3-coder:30b")
with engine.create_live_session(
    autonomy_mode="ask_risky", host_driver=demo_desktop()
) as session:
    session.start("Make the note bold, then send it.")
    for event in session.events():
        if event.type is LiveEventType.APPROVAL_REQUIRED:
            session.decline(event.approval_id)  # Or approve(). Ask a person here.
    print(session.result().state.value)
```

`examples/sdk_09_live_session.py` runs the same thing offline with a scripted provider.

**Autonomy modes**

| Mode | What happens |
| --- | --- |
| `dry_run` (default) | Shows each proposed action. Runs nothing and launches no browser. |
| `guide` | Emits an overlay hint for each action. The person does the work. |
| `ask_risky` | Runs low-risk actions and asks before risky ones. |
| `drive` | Runs without asking, except for actions the policy always blocks. |

Text typed on the desktop must appear in the objective, your guidance, or a page the model saw. Otherwise `ask_risky` asks, with the code `unsourced_value` on the proposal, and `drive` refuses. Derived values, such as a sum, also ask.

`result().unsourced` names values in the final answer that the session never saw: any number, and a short answer as a whole. They are made up or worked out by the model, so check them. A made-up word inside a longer sentence is not found.

If a session did something and the model claims success, the disposition is `objective_completed`, even if the model wrote `answer_produced`. `proposed_disposition` keeps what it wrote. A label is not a verification.

**`create_live_session` options**

- `fixture_root` adds the fixture browser. `browser_attachment` is `isolated` (default), `persistent_profile` (needs `profile_dir`), or `cdp_attach` (needs `cdp_url`). Every mode stays inside the fixture origin.
- `host_driver` adds a desktop. `FakeHostDriver` is in memory. A real driver also needs `allow_host_desktop: true` in the policy; none ships yet.
- `excluded_apps` and `excluded_domains` are added to the policy's lists.
- `max_steps`, `timeout_seconds`, `max_tokens`, and `approval_ttl_seconds` bound the session.
- `expect_screen` takes `ScreenCheck` items that describe the wanted end state on the desktop. It needs a `host_driver`. The runtime tests them on a fresh view, and only then is the result `verified`. Write them yourself; never fill them from model output.

Options only narrow the policy: if the two disagree on the mode, the stricter one applies. The `experimental-visual` profile does not offer live sessions.

**`LiveSessionHandle`**

- `events()` yields events until the session ends; `events_since(sequence)` does not block. `on_event=` is a callback alternative.
- `wait()` returns when the session ends, pauses, or needs approval.
- `steer(text)` adds guidance for the next model turn. `submit_input(text)` first tries a fast command such as `scroll down`, `pause`, or `cancel`, which needs no model.
- `approve(id)` and `decline(id)` answer the pending approval. A wrong or used id raises an error. A late one returns `expired` and runs nothing.
- `pause()`, `user_takeover()`, and `resume()` hold and continue. `cancel()` and two quick `register_escape_press()` calls stop the session.
- `close()` cancels and releases everything; the `with` block calls it.
- `result()` is the final state. `telemetry()` and `engine.artifacts(session.session_id)` work as they do for missions.

**Limits.** Live answers are always `unverified`. Cancel takes effect before the next action; a model or tool call already running finishes first, and `close()` abandons it after a grace period. Sessions live in memory and do not survive a restart. Risk labels are heuristics, so use `drive` only where a wrong label is acceptable.

## Loopback Control Bridge

`LiveBridge` lets a separate local program, such as an overlay, drive live sessions. From the command line:

```bash
vi-agent live-serve --provider scripted --fake-desktop --mode ask_risky
```

The first line printed is JSON with `host`, `port`, and `token`. Read it through a pipe and do not log it: whoever has the token can control the session. SIGINT or SIGTERM cancels the session and stops the bridge.

From Python, pass a function that creates a session:

```python
from virtual_insanity import AutonomyMode
from virtual_insanity.sdk.bridge import LiveBridge

def create(options):
    return engine.create_live_session(
        autonomy_mode=options.mode,
        excluded_apps=options.excluded_apps,
        excluded_domains=options.excluded_domains,
        host_driver=demo_desktop(),
    )

async with LiveBridge(create, max_mode=AutonomyMode.ASK_RISKY) as bridge:
    ...
```

**Protocol (version 1).** One JSON object per line, in each direction, at most 64 KiB. The first line must be `{"type":"auth","token":"..."}`; the reply is `hello`. Any command may carry an `id`, which its `ack` or `error` repeats.

| Command | Fields | Who |
| --- | --- | --- |
| `start_session` | `objective`; optional `mode`, `excluded_apps`, `excluded_domains` | Any client, when no session is running |
| `steer` | `text` (a fast command or guidance) | Owner |
| `approve`, `decline` | `approval_id` | Owner |
| `resume` | | Owner |
| `cancel`, `escape_press`, `user_takeover`, `status` | | Any authenticated client |

The connection that starts a session owns it and receives its events:

```json
{"protocol_version":1,"type":"event","event":"approval_required","seq":7,"session_id":"...","approval_id":"...","target_label":"Send"}
```

`event` is one of `state_changed`, `action_proposed`, `approval_required`, `overlay_hint`, `step_completed`, `canceled`, `failed`, or `completed`.

- `--mode` is a ceiling. A client gets `dry_run` unless it asks for more, and never more than the ceiling.
- If the owner disconnects, the session is canceled.
- `user_takeover` holds the session until `resume` or `cancel`.
- Only `127.0.0.1` and `::1` are accepted as hosts ([ADR 0016](adr/0016-live-session-exposure-and-loopback-bridge.md)).

## CLI Parity

`vi-agent run` enforces the exact same profiles via `--profile`:

```bash
vi-agent run "Smoke check" --dry-run --profile restricted-preview --json
```

`vi-agent live` runs a live session. This one is offline and shows what would happen:

```bash
vi-agent live "scroll down" --provider scripted --fake-desktop
```

- `--mode` defaults to `dry_run`. `--browser-mode`, `--cdp-url`, `--profile-dir`, `--exclude-app`, and `--exclude-domain` match the SDK options.
- `--provider ollama` uses the local model. `--provider scripted --script steps.jsonl` replays recorded steps.
- At a terminal, approvals are asked for (`accept`, `decline`, `cancel`). Otherwise they are declined, and the command says how many. `--interactive` forces the prompt, for example to pipe answers in.
- `--json-events` prints one JSON event per line, then a `result` line. The exit code is 0 only when the session completes.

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
9. `examples/sdk_09_live_session.py` — Interactive live session with approval (offline)

## Known Limitations

- Pre-release (`0.6.0a1`), synchronous missions. Live sessions run on a background thread.
- Providing an `AnswerAcceptance` contract enables trusted runtime verification; it never guarantees that a model will succeed.
- Multi-step desktop artifact round-trips, unqualified visual+programmatic workflows, open-internet browsing, and `python_execute` remain disabled.
- Token counts depend on the local model provider reporting usage metadata.
