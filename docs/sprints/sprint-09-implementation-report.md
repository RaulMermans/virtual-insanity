# Sprint 9 Implementation Report — Interactive Live Agent (offline foundation)

**Date:** 2026-12-24
**Base commit:** `473e3fd`
**Status:** `SPRINT_09_OFFLINE_COMPLETE_HARDWARE_PENDING`

No language model ran in this sprint. Nothing here measures competence or model latency. See the [plan](sprint-09-plan.md) and [ADR 0015](../adr/0015-interactive-live-agent.md).

## 1. What was built

| Phase | Built | Covered by offline tests |
| --- | --- | --- |
| 1. Browser attachment | `browser/attachment.py`; modes `isolated` (default), `persistent_profile`, `cdp_attach` | Personal profiles, non-loopback endpoints, dead ports, and mismatched options are refused. Attaching to a real external Chromium process uses one tab and leaves the browser running. |
| 2. Autonomy | `execution/autonomy.py`; modes `dry_run`, `guide`, `ask_risky`, `drive`; risk levels, exclusions, redaction, approval gate | Approvals are single use, expire, and bind to one action and target. Unknown targets need approval. SDK profiles cannot be widened. |
| 3. Live session | `core/live_session.py`, `core/fast_path.py`, `execution/tool_actuator.py` | Cancel, pause, steer, approve, budgets, one teardown, no repeated steps on resume. Fast commands make no model call. An injected page cannot escalate or approve. |
| 4. Host desktop | `desktop/host_driver.py`, `desktop/fake_host.py` | Accessibility-node path, guide overlays, excluded and private windows, takeover, redaction, changed or covered targets, stubs. |
| 5. Closure | `scripts/live_smoke.py`, `make live-smoke`, [ADR index](../adr/README.md), ADR 0015, [8B closure note](sprint-08b-closure-note.md) | `tests/integration/test_live_smoke.py` |

`core/agent.py`, `desktop/session.py`, `core/verification.py`, `models/`, `evals/`, and the dependency files are unchanged.

## 2. Commands and results

These are the steps of `.github/workflows/ci.yml`, run locally on the final tree, plus `make live-smoke`.

| Command | Result |
| --- | --- |
| `uv run ruff check .` | Passed |
| `uv run ruff format --check .` | Passed, 187 files |
| `uv run mypy src` | Passed, 77 files |
| `uv run pytest -q` (container as is) | **1 failed**, 610 passed, 17 skipped |
| `uv run pytest -q` (matching-Chromium workaround) | **1 failed**, 626 passed, 1 skipped |
| gitleaks v8.30.1 | No leaks, 52 commits |
| `uv run vi-agent doctor --json` | Exit 0 |
| `uv run vi-agent run "Hello World" --dry-run --json` | Exit 0 |
| `uv run python evals/run_programmatic.py` | `failed: 0` |
| `make live-smoke` (container as is) | 6 passed, 1 skipped (browser) |
| `make live-smoke` (matching-Chromium workaround) | 7 passed |

Baseline before Sprint 9: 1 failed, 316 passed, 7 skipped.

**The failure predates this sprint.** `tests/security/test_workspace_hardening.py::test_unknown_file_id_lists_valid_ids` expects a path error, but the audio tool checks for Whisper weights first and reports `capability_unavailable` where they are missing. The test was neither changed nor skipped.

**Skips.** One test needs `--run-live-ollama`. The other 16 need Chromium: the lockfile's Playwright wants revision 1259 and the container has 1243. The workaround is a directory of symlinks outside the repository, selected with `PLAYWRIGHT_BROWSERS_PATH`.

**Ollama switch.** With no server, `VI_LIVE_SMOKE_PROVIDER=ollama` fails with "ollama is not reachable". Against a throwaway local HTTP stub that returned fixed tool calls, it passed 7 of 7. That proves the wiring, not a model.

**Hosted CI has not validated anything.** All 66 workflow runs visible at the time of the audit ended in failure with zero jobs. The likely cause is `${{ runner.temp }}` in the job-level `env`, where the `runner` context is not available. The workflow was left unchanged because it is outside this sprint.

## 3. Known limits

- Every attachment mode is limited to the fixture site. Attaching to a real Chrome does not permit real websites.
- In `cdp_attach`, downloads are refused, and a popup from the session's tab is closed after it opens rather than blocked beforehand.
- The SDK, CLI, and agent graph do not expose attachment, the live session, or host control. The agent graph has no operator, so under `ask_risky` it refuses risky actions.
- `excluded_domains` checks the URL requested from `web_fetch`, not redirects or search snippets.
- Risk comes from roles and labels. A misleading label can be rated too low.
- The browser fast path supports only opening allowed addresses. Scroll and tab commands go to the model there, and work directly on the host desktop.
- Cancelling does not interrupt a model or tool call already running.
- Session state is lost if the process exits. Answers are always `unverified`.
- Tests of host control prove the guard around a driver, not any real operating system.

## 4. Hardware validation checklist

Record results in new files under `evals/results/sprint-09-*.json`. Never overwrite older files. Follow [the model qualification runbook](../runbooks/model-qualification.md): local Ollama only, no model downloads, models run one at a time.

### 4.1 Baseline

1. Run `uv sync --locked --group dev`, then `uv run playwright install chromium`.
2. Run `make check` and `uv run python scripts/live_smoke.py --require-browser`. **Pass:** 7 of 7 smoke checks. The Whisper test passes only where the weights are installed.

### 4.2 Local Ollama

1. List installed tags: `curl -sS http://127.0.0.1:11434/api/tags`.
2. Run the smoke with a real model, five times for each candidate:

   ```bash
   VI_LIVE_SMOKE_PROVIDER=ollama VI_ACTION_PROTOCOL=ollama_tools VI_MODEL_ID=qwen3-coder:30b make live-smoke
   ```

   **Pass:** `host-edit` and `fixture-browser` pass in all five runs. Report the count either way.
3. Run the existing regression subset from the runbook to confirm the agent graph has not regressed.

### 4.3 Attach to real Chrome

1. Start Chrome with a **dedicated** profile. Recent Chrome versions ignore the debugging port on the default profile.

   ```bash
   google-chrome --remote-debugging-port=9222 --user-data-dir="$HOME/.vi-chrome"
   ```

2. Open two tabs by hand, then run this from the repository root. It was checked here against headless Chromium.

   ```bash
   uv run python -c '
   from virtual_insanity.browser import BrowserAttachment, BrowserSession

   attachment = BrowserAttachment(mode="cdp_attach", cdp_endpoint="http://127.0.0.1:9222")
   session = BrowserSession(attachment)
   try:
       session.start("evals/fixtures/browser/site", timeout_seconds=30)
       page = session.call("navigate", {"path": "/metrics.html"}, timeout_seconds=10)
       print("Northwind-42" in page["text"])
   finally:
       session.close()
   '
   ```

   **Pass:** it prints `True`, a third tab opens and closes, both of your tabs are unchanged, and Chrome keeps running.
3. Close Chrome when finished. Any local program can control it while the port is open.

### 4.4 Latency

No targets were measured. Record the median and worst of at least 20 runs, with the model tag and hardware:

- fast command to visible effect (`fast-path` in the smoke output is the fake-desktop floor);
- objective to first proposed action;
- approval to completed action;
- cancel to teardown, including during a long model call.

Agree on targets with the owner before treating any number as a pass.

### 4.5 Native host driver

1. Implement `HostDesktopDriver` for one operating system and return it from `native_host_driver`. Keep policy out of the driver; `HostActuator` applies it.
2. Use a throwaway user account with no real credentials.
3. Verify in this order, stopping at the first failure:
   1. Capture with a password manager visible behind another window. **Pass:** its pixels are masked in the saved frame.
   2. Bring the password manager to the front. **Pass:** no capture and no input.
   3. `guide` mode. **Pass:** overlays appear in the right place, including on scaled and secondary displays, and nothing is clicked.
   4. `ask_risky` mode. **Pass:** a Send button waits for approval, and declining does nothing.
   5. Move the mouse during a run. **Pass:** the agent stops before its next input. The driver must not mistake its own input for the user's.
   6. `drive` mode in a plain text editor.
4. Only then consider enabling `allow_host_desktop` anywhere outside tests.
