# Sprint 09 Plan — Interactive Agent Foundation (Offline)

**Date:** 2026-12-24
**Branch:** `claude/festive-pasteur-xsw6l8` from `473e3fd` (`main`)
**Nature:** Deterministic foundation only. No inference, no GPU, no IRIS, no prompt or grounding changes. Nothing here is a competence claim.

## Gate 0 — baseline before any change

Container: Linux, Python 3.12.3 through `uv`, no Ollama, no Whisper weights, no desktop worker image.

| Check | Result |
| --- | --- |
| `uv run ruff check .` | pass |
| `uv run ruff format --check .` | pass (171 files) |
| `uv run mypy src` | pass (70 files) |
| `uv run pytest` | **1 failed, 316 passed, 7 skipped** |
| `uv run vi-agent doctor --json` | `ok: true` |
| `uv run vi-agent run "Hello World" --dry-run --json` | `dry_run_completed` |
| `uv run python evals/run_programmatic.py` | `failed: 0` |

### Pre-existing problems (not caused or hidden by this sprint)

1. **`tests/security/test_workspace_hardening.py::test_unknown_file_id_lists_valid_ids` fails.** `audio_transcribe_handler` checks that Whisper weights are installed before it checks the file id. On any machine without `faster-whisper-small` the test sees `capability_unavailable` instead of `workspace_path_rejected`. The test depends on the machine it was written on. It is left failing and is counted in every result below.
2. **Hosted CI has never executed.** All 66 runs of `.github/workflows/ci.yml` ended in `failure` with **0 jobs**. The likely cause is `${{ runner.temp }}` in the job-level `env`, where the `runner` context is not available, so GitHub rejects the file. "CI" in this sprint means the same commands run locally.
3. **Six browser tests skip** because the lockfile resolves Playwright 1.66.0, which wants Chromium r1259, and the container ships r1243. A directory of symlinks outside the repository, selected with `PLAYWRIGHT_BROWSERS_PATH`, makes them run: 7 passed. Results below state which browser setup was used.

## What already exists

| Phase | Existing | Missing |
| --- | --- | --- |
| 1 | `BrowserSession`: fresh context, fixture origin, worker process, teardown | Any attachment other than isolated |
| 2 | `ExecutionPolicy` + `authorize_action`: registry-trusted permissions, fail closed | Autonomy modes, per-target risk, exclusions, human approval |
| 3 | Agent `StateGraph`; deadline cancellation; `ScriptedProvider` | Operator cancel, steering, pause, approval, fast path |
| 4 | Isolated Docker desktop (ADR 0011) | Any host-desktop contract |

No overlap with Sprint 08b, which changed research search, thinking-model budgets, and final-turn handling.

`policies/default.yaml` and `src/virtual_insanity/resources/default.yaml` are byte-identical. `paths.default_policy_path()` loads the packaged `resources/default.yaml`; the repository copy is only a fallback. A test will keep them equal.

## Scope and design

**Phase 1.** `BrowserAttachment` describes the mode and is validated before anything launches. `BrowserSession()` with no argument stays isolated. All modes keep the fixture-origin boundary: attaching to a real Chrome does not open the internet. In `cdp_attach` the runtime owns one tab, routes only that tab, and never touches the operator's other tabs.

**Phase 2.** `execution/autonomy.py` holds modes, risk classes, exclusions, redaction, and the approval gate. The default mode is `drive`, which is today's behavior. `authorize_action` applies the policy's mode and exclusions, so the existing agent also fails closed.

**Phase 3.** `LiveSession` is a small LangGraph `StateGraph` using LangGraph `interrupt` for approval and pause. It is not a custom loop (`AGENTS.md`). `core/agent.py` is not changed.

**Phase 4.** `HostDesktopDriver` protocol, an enforcing `HostActuator`, a `FakeHostDriver`, and native stubs that raise `NotImplementedError`. Host control needs `allow_host_desktop: true`, default false.

**Phase 5.** `make live-smoke`, ADR index, ADR 0015, Sprint 08b closure note, implementation report.

## Files

| Phase | Create | Edit |
| --- | --- | --- |
| 1 | `browser/attachment.py`, `tests/security/test_browser_attachment.py` | `browser/{session,runtime,tools,__init__}.py`, `core/errors.py` |
| 2 | `execution/autonomy.py`, `tests/unit/test_autonomy.py`, `tests/security/test_approval_gate.py` | `execution/{policy,base,__init__}.py`, both `default.yaml`, `sdk/profiles.py` (carry new fields through the intersection) |
| 3 | `core/{live_session,fast_path}.py`, `execution/tool_actuator.py`, tests | `observability/events.py` (known tool ids) |
| 4 | `desktop/{host_driver,fake_host}.py`, tests | — |
| 5 | `scripts/live_smoke.py`, `docs/adr/{README,0015-*}.md`, closure note, report | `Makefile`, `docs/STATUS.md`, `docs/ROADMAP.md`, `CHANGELOG.md` |

## Risks

| Risk | Handling |
| --- | --- |
| Attaching to the operator's Chrome damages their session | Own tab only; page-level routing; disconnect on close; tested against an external Chromium process |
| Page text or model output forges an approval | Decisions enter only through the operator call; approval ids never reach the model; approvals bind to one exact action |
| Labels used for risk come from untrusted pages | Unknown targets need approval. Label matching is a heuristic, not the boundary; policy and exclusions are |
| New policy fields silently dropped by the SDK profile intersection | Carried through and tested |
| A second execution path drifts from the agent | It uses the same registry, `authorize_action`, and providers |

## Acceptance

**Offline (this sprint):** every phase gate runs ruff, format, mypy, and pytest. No new failures relative to Gate 0. `make live-smoke` completes with the scripted provider.

**Hardware (not claimed):** local Ollama behind `LiveSession`; `cdp_attach` against the operator's Chrome; approval, cancel, and takeover latency; native host drivers.
