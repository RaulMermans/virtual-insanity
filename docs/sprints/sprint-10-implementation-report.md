# Sprint 10 Implementation Report — Live session wiring and loopback bridge (offline)

**Date:** 2026-12-24
**Base commit:** `b89e5ce`
**Status:** `SPRINT_10_OFFLINE_FREEZE_HARDWARE_PENDING`

No language model ran in this sprint. Nothing here measures competence or model latency. See the [plan](sprint-10-plan.md), [ADR 0016](../adr/0016-live-session-exposure-and-loopback-bridge.md), and the [SDK guide](../SDK.md).

## 1. What was wired

| Phase | Wired | Covered by offline tests |
| --- | --- | --- |
| 1. Execution | One session can use the fixture browser, workspace tools, and host desktop together. The provider factory can replay multi-step scripts. The browser starts inside the session. Traces now include model calls, tokens, and state changes. | `tests/integration/test_live_wiring.py`: multi-turn scripts across surfaces, approvals, takeover, start-up failures, telemetry, all three attachment modes |
| 2. SDK and CLI | `VirtualInsanity.create_live_session`, `LiveSessionHandle`, `vi-agent live`, `examples/sdk_09_live_session.py` | `tests/unit/test_sdk_live.py`, `tests/integration/test_cli_live.py`: every operator control, policy narrowing, release on close and at exit, declines when nobody is present |
| 3. Bridge | `sdk/bridge.py` (`LiveBridge`), `vi-agent live-serve` | `tests/security/test_live_bridge.py`: bind and token refusal, full lifecycle, ownership, stale approvals, malformed input, disconnect, shutdown |
| 4. Closure | `evals/cases/live-scripted.jsonl` with its runner, `make live-smoke` over the bridge, documents | `tests/eval/test_live_scripted_eval.py`, `tests/integration/test_live_smoke.py` |

`core/agent.py`, `desktop/session.py`, `core/verification.py`, prompts, grounding, dependencies, `uv.lock`, and examples 01–08 are unchanged. `pyproject.toml` gained one lint setting, for the import order in `scripts/live_smoke.py`.

## 2. Commands and results

These are the steps of `.github/workflows/ci.yml`, run locally on the final code, plus the live checks. The test suite ran in parallel parts that together cover all of `tests/`; the counts are totals.

| Command | Result |
| --- | --- |
| `uv run ruff check .` | Passed |
| `uv run ruff format --check .` | Passed, 196 files |
| `uv run mypy src` | Passed, 79 files |
| `uv run pytest` (container as is) | 693 passed, 0 failed, 28 skipped |
| `uv run pytest` (matching-Chromium workaround) | 719 passed, 0 failed, 2 skipped |
| gitleaks v8.30.1 | No leaks |
| `uv run vi-agent doctor --json` | Exit 0 |
| `uv run vi-agent run "Hello World" --dry-run --json` | Exit 0 |
| `uv run python evals/run_programmatic.py` | `failed: 0` |
| `uv run python evals/run_live_scripted.py` (matching-Chromium workaround) | 10 passed, 0 failed, 0 skipped |
| `make live-smoke` (container as is) | 8 passed, 0 failed, 1 skipped (browser) |
| `make live-smoke` (matching-Chromium workaround) | 9 passed, 0 failed, 0 skipped |

| Gate | Container as is | Matching Chromium |
| --- | --- | --- |
| 0 (baseline) | 612 passed, 17 skipped | 628 passed, 1 skipped |
| 1 | 624 passed, 24 skipped | 647 passed, 1 skipped |
| 2 | 660 passed, 24 skipped | 683 passed, 1 skipped |
| 3 | 686 passed, 25 skipped | 709 passed, 2 skipped |
| 4 | 693 passed, 28 skipped | 719 passed, 2 skipped |

**Skips.** One test needs `--run-live-ollama`. One needs IPv6 loopback, which this container lacks, so the bridge on `::1` is untested. The other 26 need Chromium: the lockfile's Playwright wants revision 1259 and the container has 1243. The workaround is a directory of symlinks outside the repository, selected with `PLAYWRIGHT_BROWSERS_PATH`.

**Existing examples.** 01–08 were run on the base commit and on this tree and printed the same output apart from ids. Without Ollama or the desktop image, 01–06 end in an error result on both, so this checks their contract, not their success path.

**Ollama switch.** Against a throwaway local HTTP stub that returned fixed tool calls, `VI_LIVE_SMOKE_PROVIDER=ollama make live-smoke` passed 9 of 9, and `vi-agent live` completed in `cdp_attach` mode against a separate headless Chromium. That proves the wiring, not a model.

**Hosted CI** still fails on every push, as before this sprint. The likely cause is `${{ runner.temp }}` in the job-level `env`. The workflow was left unchanged.

## 3. Deviations and known limits

- **Takeover holds instead of closing.** The session pauses with its resources open so the user can hand control back. Cancel, disconnect, or shutdown releases them.
- **`resume` was added** to the bridge commands. Without it, a takeover could only end in cancel.
- **`dry_run` launches no browser**, so it cannot show page content or report an excluded page. It shows only what the model proposes.
- **One session per bridge**, owned by the connection that started it.
- `workspace_write` and file tools run in a forked worker process. Python warns that forking a process with several threads can deadlock the child. The tool time limit covers that case, but it is untested on macOS.
- Cancel waits for a model or tool call already running. `close()` abandons it after five seconds, and its outcome is discarded.
- The bridge trusts programs running as the same user, and does not encrypt loopback traffic.
- `AGENTS.md` still says "Apache-pending tree", although Apache 2.0 was approved in Sprint 9. It is the owner's file, so it was not edited.
- The limits in section 3 of the [Sprint 9 report](sprint-09-implementation-report.md) still apply, except that the SDK and CLI now expose live sessions.

## 4. Offline Freeze Point

The offline part of the live agent is complete. More offline work would be guesses about hardware nobody has measured. **Do not build these until section 5 has been run on the target machine:**

| Frozen | Why it must wait |
| --- | --- |
| A native `HostDesktopDriver` (macOS Accessibility and ScreenCaptureKit, Windows UI Automation, or X11/Wayland) | Permissions, coordinate scaling, and telling the user's input from the agent's can only be checked on the real system |
| Prompt, grounding, model choice, and latency tuning for live sessions | There is no measurement of a real model on this path |
| Voice input, overlay rendering, and hotkey ergonomics | They depend on real response times and a real display |
| Real websites in attached Chrome | It needs its own threat review; every mode is limited to the fixture site |
| Remote or multi-user bridge access, or durable sessions | No use case yet, and each weakens a decision in ADR 0016 |

Allowed meanwhile: bug fixes, security fixes, and documentation. A change to the bridge protocol needs a new `protocol_version`.

## 5. Day 1 hardware tests

Run from the repository root, in this order. Stop at the first failure. Record results in new files under `evals/results/sprint-10-*.json` and never overwrite older ones. Follow the [model qualification runbook](../runbooks/model-qualification.md): local Ollama only, one model at a time.

### 5.1 Baseline without a model

```bash
uv sync --locked --group dev
```

```bash
uv run playwright install chromium
```

```bash
make check
```

```bash
uv run python scripts/live_smoke.py --require-browser
```

```bash
uv run python evals/run_live_scripted.py
```

**Pass:** 9 of 9 smoke checks and 10 of 10 cases, with nothing skipped.

### 5.2 Real model, fake desktop

```bash
curl -sS http://127.0.0.1:11434/api/tags
```

```bash
VI_LIVE_SMOKE_PROVIDER=ollama VI_ACTION_PROTOCOL=ollama_tools VI_MODEL_ID=qwen3-coder:30b make live-smoke
```

Run the smoke five times for each candidate model. **Pass:** `host-edit` and `fixture-browser` pass in all five. Report the count either way.

Then watch one session by hand. It asks before sending:

```bash
uv run vi-agent live "Make the note bold, then send it." --provider ollama --model qwen3-coder:30b --protocol ollama_tools --fake-desktop --mode ask_risky
```

### 5.3 Your own Chrome, dedicated profile

```bash
google-chrome --remote-debugging-port=9222 --user-data-dir="$HOME/.vi-chrome"
```

Open two tabs by hand. In a second terminal:

```bash
uv run vi-agent live "Open /metrics.html and answer with the active site code." --provider ollama --model qwen3-coder:30b --protocol ollama_tools --browser-fixture evals/fixtures/browser/site --browser-mode cdp_attach --cdp-url http://127.0.0.1:9222 --mode ask_risky
```

**Pass:** the answer is `Northwind-42`, a third tab opens and closes, your two tabs are unchanged, and Chrome keeps running. Close Chrome afterwards: any local program can control it while the port is open.

### 5.4 Bridge

```bash
uv run vi-agent live-serve --provider ollama --model qwen3-coder:30b --protocol ollama_tools --fake-desktop --mode ask_risky
```

Connect the interface prototype using the printed address and token. **Pass:** killing the interface while an approval is pending cancels the session, and the pending action never runs.

### 5.5 Latency, then the native driver

Measure latency as described in section 4.4 of the Sprint 9 report and agree on targets with the owner. Only then start a native driver, following section 4.5 there.
