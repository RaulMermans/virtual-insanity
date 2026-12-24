# Sprint 10 Plan — Wiring, SDK/CLI exposure, loopback control bridge (offline)

**Date:** 2026-12-24
**Base commit:** `b89e5ce` (`main`)
**Nature:** Deterministic wiring only. No inference, no GPU, no native OS bindings, no prompt or grounding changes. Nothing here is a competence claim.

## Gate 0 — baseline before any change

Container: Linux, Python 3.12 through `uv`, no Ollama, no Whisper weights, no desktop worker image.

| Check | Result |
| --- | --- |
| `uv run ruff check .` | pass |
| `uv run ruff format --check .` | pass (187 files) |
| `uv run mypy src` | pass (77 files) |
| `uv run pytest` (container as is) | 612 passed, 0 failed, 17 skipped |
| `uv run pytest` (matching-Chromium workaround) | 628 passed, 0 failed, 1 skipped |
| gitleaks v8.30.1 | no leaks, 55 commits |
| `uv run vi-agent doctor --json` | exit 0 |
| `uv run vi-agent run "Hello World" --dry-run --json` | exit 0 |
| `uv run python evals/run_programmatic.py` | `failed: 0` |
| `make live-smoke` (container as is) | 6 passed, 0 failed, 1 skipped (browser) |
| `make live-smoke` (matching-Chromium workaround) | 7 passed, 0 failed, 0 skipped |

The workaround is the one from Sprint 9: the lockfile's Playwright wants Chromium r1259, the container ships r1243, so a directory of symlinks outside the repository is selected with `PLAYWRIGHT_BROWSERS_PATH`. The remaining skip needs `--run-live-ollama`.

Hosted CI still fails on every push, including `main`. "CI" in this sprint means the same commands run locally.

### Root metadata changes from Sprint 9

Clean and intentional. Commit `a15a7be` records the owner's approval.

- `LICENSE` is the canonical Apache 2.0 text; it differs from apache.org only by a leading blank line.
- `NOTICE` holds the project name and copyright line.
- `pyproject.toml` uses the SPDX form `license = "Apache-2.0"` with `license-files`, and drops the proprietary classifier. A built wheel carries `License-Expression: Apache-2.0` and both files.
- `spaces/README.md` front matter says `license: apache-2.0`.
- One leftover: `AGENTS.md` still says "this Apache-pending tree". It is the owner's constitution, so it is reported, not edited.

## Wiring audit

### Already connected

- `LiveSession` accepts any `ModelProvider`, so the factory's Ollama provider works with it. Every proposal passes `describe` → `decide` → permit → `perform`.
- `ToolActuator` reuses the registry, `authorize_action`, and `BrowserSession`, and `BrowserSession` accepts every attachment mode.
- `HostActuator` guards any `HostDesktopDriver`.
- `steer()` reaches the next model call. Approval, pause, and takeover hold and resume without repeating steps.

### Still disconnected

| # | Gap | Phase |
| --- | --- | --- |
| 1 | A session has one actuator, so it cannot use the browser and the host desktop together | 1 |
| 2 | The factory's `scripted` provider is always empty, so nothing built through the factory can run a multi-step offline script | 1 |
| 3 | A takeover can only come from the driver. An external client has no way to report one | 1 |
| 4 | Traces omit session start, model calls, tokens, modality, action ids, and state changes, so `RunTelemetry` reads as if nothing happened. A canceled session has no terminal status, and `block` is not counted as a denial | 1 |
| 5 | Cancelling cannot release resources while a model call is in flight | 1 |
| 6 | The browser must be started before the session exists, so a launch cannot be canceled or reported as a session failure | 1 |
| 7 | The fixture origin has a random port, so an operator cannot type a fast `open` command for it | 1 |
| 8 | Mid-session fast commands are accepted after the session ended and then silently dropped | 1 |
| 9 | With an excluded domain, the start page is still shown to the model | 1 |
| 10 | Running any non-browser tool first hides the start page from the model | 1 |
| 11 | Nothing in the SDK or CLI reaches `LiveSession`, and `policy.allow_non_dry_run` is not checked on that path | 2 |
| 12 | `run` and `resolve_approval` block their caller, so a UI cannot steer or cancel without its own threads | 2 |
| 13 | No control channel for another process | 3 |
| 14 | No live-session eval cases, and `live_smoke.py` builds its sessions by hand | 4 |

## Design

**One execution path.** SDK, CLI, bridge, evals, and smoke all build sessions through `VirtualInsanity.create_live_session`. `core/agent.py`, `desktop/session.py`, `core/verification.py`, prompts, and grounding are not touched.

**Handle.** `LiveSessionHandle` runs the session on a background thread. The caller iterates events and answers them. Operator calls never block on the model.

**Authority.** Arguments can only narrow the policy: the stricter mode wins and exclusions are added. A real host driver needs `allow_host_desktop: true` in the operator's policy. The in-memory fake does not, because it touches nothing.

**Dry run.** Default mode in the SDK and CLI. It launches no browser.

**Bridge.** Standard-library `asyncio`, one JSON object per line over loopback TCP. Only the literal addresses `127.0.0.1` and `::1` are accepted. Each process makes a new token and every connection must send it first. The connection that starts a session owns it; only the owner may steer or approve. Losing the owner cancels the session. The operator's launch options set the browser, inputs, and highest mode, and a client can only narrow them.

## Files

| Phase | Create | Edit |
| --- | --- | --- |
| 1 | `tests/integration/test_live_wiring.py` | `core/live_session.py`, `execution/tool_actuator.py`, `browser/session.py` (close during start), `models/{factory,scripted}.py`, `observability/events.py`, `sdk/telemetry.py`, `desktop/fake_host.py` (shared demo desktop) |
| 2 | `sdk/live.py`, `examples/sdk_09_live_session.py`, SDK and CLI tests | `sdk/{client,__init__}.py`, `__init__.py`, `cli.py`, `docs/SDK.md` |
| 3 | `sdk/bridge.py`, `tests/security/test_live_bridge.py`, ADR 0016 | `cli.py` (`live-serve`), `docs/SDK.md` |
| 4 | `evals/cases/live-scripted.jsonl`, `evals/run_live_scripted.py`, its test, the report | `scripts/live_smoke.py`, `Makefile`, `STATUS`, `ROADMAP`, `CHANGELOG`, threat model |

## Acceptance (offline)

- Each phase ends with ruff, format, mypy, and pytest passing with no regression from Gate 0.
- One scripted session drives the fixture browser and the fake host desktop, in every attachment mode.
- `guide` changes nothing. Decline never runs the action. Accept runs it once and repeats nothing.
- Cancel, takeover followed by cancel, client disconnect, and server shutdown each leave the driver closed and no browser process.
- The bridge refuses non-loopback hosts, missing or wrong tokens, malformed input, and stale approval ids, and keeps running.
- Existing SDK examples, evals, and CLI commands are unchanged.

**Hardware (not claimed):** real models, latency, the operator's own Chrome, and native host drivers.
