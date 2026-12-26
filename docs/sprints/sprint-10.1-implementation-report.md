# Sprint 10.1 Report — Computer-use technology evaluation and execution architecture

**Date:** 2026-12-26
**Base commit:** `550d56b`
**Status:** `SPRINT_10_1_EXECUTION_ARCHITECTURE_READY_HARDWARE_PENDING`

No model ran, no weights were downloaded, no real desktop was touched, and nothing here is evidence about the EVO X3.

## 1. Decisions

| Question | Answer |
| --- | --- |
| Make NOCA the runtime? | **No-go** |
| Copy NOCA controller code? | **No-go** |
| Use NOCA as a reference? | **Go,** done in ADR 0017 |
| NOCA's computer controller as an optional driver? | **Conditional go,** decided at Gate 3. It cannot work on Wayland |
| Adopt the FlashCUA stack? | **No-go:** needs NVIDIA data-center GPUs and has no approval layer |
| Adopt its portable techniques? | **Go,** one at a time, each measured at Gate 4 |
| Actor models to test | `qwen3.6:35b` (baseline), `qwen3.8:27b-q4_K_M`, `qwen4:35b-a3b-q4_K_M` |
| Grounding models to test | `qwen2.5vl:7b` (baseline), UI-Venus-1.5-8B, and the actors themselves |
| New execution interface? | **No.** Extend `HostDesktopDriver` when the first native driver exists |
| Background agent? | **No-go** until Gates 3 and 5 pass and mission grants exist |
| Start hardware qualification? | **Go** |

Details: [NOCA](../integrations/noca-assessment.md), [FlashCUA and Skydive](../integrations/flashcua-skydive-assessment.md), [models](../evals/model-qualification-matrix.md), [ADR 0017](../adr/0017-execution-backends-behind-the-host-contract.md), [operating model](../AUTONOMY.md), [runbook](../runbooks/evo-x3-qualification.md), [roadmap](../ROADMAP.md).

## 2. Implemented and researched

**Implemented**

- **A defect fix** in `HostActuator`. See section 4.
- **The hardware campaign:** `evals/run_hardware_campaign.py` with `evals/hardware/` (schema, probes, fixtures, runner, graders) and ten session cases.
- **CI:** Chromium is installed, so browser tests run.
- **Tests:** 8 cases for the fix and 36 for the campaign.

**Designed or researched only:** everything else, including receipts, capability discovery, frame timing, mission grants, and checkpoints. None of it has code.

## 3. Architecture audit

### Capability map

| Capability | State | Evidence |
| --- | --- | --- |
| Agent graph (LangGraph), programmatic tools | Live-qualified | Sprint 2.2 results |
| Restricted SDK | Live-qualified | `sprint-07-sdk-qualification.json` |
| Fixture browser | Live-qualified on fixtures | 10/11, `sprint-03.2-closure-*-browser-b.json` |
| Research and GAIA | Live-qualified at the course threshold | 6/20 (30%), Sprint 8B |
| Hybrid routing | Partially qualified | 12/15 to 13/15, Sprints 6 and 6.2 |
| Isolated visual desktop, grounding | Partially qualified | 6/8 missions, 12/13 grounding, Sprint 5.1 |
| Desktop file round trip | Not qualified | 0/3, blocked in the SDK |
| Live session, approvals, pause, takeover, cancel | Offline only | Sprints 9 and 10 |
| Browser attachment modes | Offline only | Tested with headless Chromium |
| Bridge, `vi-agent live`, live SDK | Offline only | Sprint 10 |
| Host desktop contract | Offline only, in-memory fake | `native_host_driver` raises |
| Hardware campaign | Offline only, rehearsed | This sprint |
| Native Linux control | Not implemented | – |
| Pictures and streaming in the live session | Not implemented | `ModelRequest` has no image field; Ollama calls use `stream: False` |
| llama.cpp or HALO provider | Not implemented | `models/factory.py` |
| Checkpoints, background missions, voice | Not implemented | ADR 0009-A defers the first |
| Latency, model choice, display route, takeover on real input | Blocked by hardware | Gates 2 to 5 |

### Duplication and debt

1. **Two desktop abstractions.** The isolated desktop (`desktop/session.py`) and the host contract each have their own observation, freshness, and action code. Merge after a native driver proves the contract.
2. **Two graphs and two ways into authorization.** The agent graph uses `authorize_action`; the live session uses `decide` and permits. They share one policy object, so this is a maintenance cost, not a bypass.
3. **`core/agent.py` is 2,657 lines.** It is the hardest file to change safely.
4. **An unused protocol.** `ExecutionAdapter` in `execution/base.py` overlaps with `LiveActuator`.
5. **Vision is fixed to one model name** in `tools/vision.py`. Harmless now; it must change when a new grounding model qualifies.
6. **Model timeout and context size** defaults suit small models. See the model matrix.

**Integration points that already work:** `HostDesktopDriver` for a desktop, `ModelProvider` for HALO or llama.cpp, and the bridge or SDK for IRIS.

## 4. Defect found and fixed

**A slow model could click something it never saw.** The host actuator checked for changes between review and execution, but not between the model's view and its proposal. In a reproduction, the model saw a "Bold" button, the button became "Archive" while the model was thinking, and the click landed on "Archive". It happened by node id and by coordinates.

The policy still judged the new target, so a "Send" button would still have needed approval. Harmless-looking controls were clicked by mistake, and slow local models make the gap wider.

The actuator now remembers the last view and refuses a different target with `stale_element`. Only the target is compared, so changes elsewhere do not block work. Seven of the new test cases fail without the fix. No real desktop was ever exposed, because no native driver exists.

## 5. CI

**Hosted status:** the last run on `main` (`550d56b`, run [51921920842](https://github.com/RaulMermans/virtual-insanity/actions/runs/51921920842)) passed. The runs before that fix failed because of a workflow error, corrected in pull request 28 before this sprint.

**Gap found:** the workflow never installed Chromium, so every browser security and integration test was skipped while the run was green.

**Fix:** the workflow installs the locked Chromium, prints the reason for each skip, and runs the smoke test with a required browser, the scripted live cases, and a campaign rehearsal. No test was changed or weakened.

**Not verified on GitHub.** The workflow runs on pull requests, `main`, and `sprint/**`, and this branch is none of these. The same commands pass here, except the Chromium installation, for which this container has its own build.

## 6. Test results

Container: Linux, Python 3.12, no GPU, Ollama, Docker, or graphical session.

| Check | Result |
| --- | --- |
| Ruff lint, format | Pass (204 files) |
| Mypy | Pass (79 files) |
| Pytest, container as is | 737 passed, 28 skipped, 0 failed |
| Pytest, with a matching Chromium | 763 passed, 2 skipped, 0 failed |
| Security tests with Chromium | 244 passed, 1 skipped, 0 failed |
| Live smoke, `--require-browser` | 9 of 9 |
| Scripted live cases | 10 of 10 |
| Programmatic evaluation | 0 failed |
| `doctor`, dry run | Exit 0 |
| Wheel built, installed in a clean environment, SDK imported | Pass; `evals/` is not in the wheel |
| Campaign rehearsal, all five gates | No failures; verdict `rehearsal` |

"Matching Chromium" is the workaround from Sprints 9 and 10: links outside the repository point the locked Playwright (build 1259) at the container's Chromium (build 1243).

**Skipped:** without Chromium, 26 browser tests; in both runs, one test that needs an IPv6 loopback and one that needs live Ollama.
**Unavailable:** the isolated desktop worker (no Docker).
**Hosted:** not run for this branch.
**Not executed, by design:** all five gates on the EVO X3.

## 7. Risks

| Risk | Why it matters | Settled by |
| --- | --- | --- |
| The EVO X3 may run Wayland | It rules out NOCA and simple X11 input on the main display | Gate 3 |
| Local models may be too slow for interactive use | Unknown for this chip; no estimate is offered | Gate 4 |
| Takeover detection on real input | A driver must tell its own input from the user's. NOCA does not | Gate 3, Sprint 12 |
| Accessibility coverage of real applications | The live session sees nothing where nodes are missing | Sprint 12 |
| Community conversions of GUI models | May lose picture quality | Gate 2 |
| ROCm or Vulkan problems on this chip | Reports conflict | Gate 4 |
| The campaign's cases are small and synthetic | They reject bad models; they do not prove real ability | Sprint 13, Sprint 18 |
| NOCA and FlashCUA are days old | Findings hold only for the pinned commits | Check again at Gate 3 |

## 8. Open questions

- Which Ubuntu version and session type does the EVO X3 run, and how much memory is given to the GPU?
- Are the Gate 2 limits acceptable to the owner?
- Are the three model downloads (about 65 GB) approved?
- What latency is good enough for Copilot? Decide after the first Gate 4 run.

## 9. Next

Sprint 11: run the campaign with the [runbook](../runbooks/evo-x3-qualification.md). The offline freeze stays: more offline features would add untested assumptions.
