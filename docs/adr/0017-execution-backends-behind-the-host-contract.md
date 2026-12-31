# ADR 0017 — Execution backends stay behind the host driver contract

- **Status:** Accepted as direction (Sprint 10.1). Only point 4a is implemented. Everything else waits for hardware qualification.
- **Related:** 0002 (hybrid execution), 0011-D (isolated visual desktop), 0015 (interactive live agent), 0016 (bridge).
- **Evidence:** [NOCA assessment](../integrations/noca-assessment.md), [FlashCUA and Skydive assessment](../integrations/flashcua-skydive-assessment.md).

## Context

The runtime must later control a native Linux desktop, perhaps through NVIDIA NOCA, and act faster than one model call per click. There are three ways to act today: registered tools, the fixture browser, and the isolated Xvfb desktop. A fourth, the host desktop, has a contract (`HostDesktopDriver`) and an in-memory fake, but no native driver.

External backends bring their own planners, permissions, and retry logic. If any of those could act without `decide()` and an `ActionPermit`, there would be two policies.

## Decision

1. **One policy boundary.** Every live action goes through `HostActuator.describe` → `decide` → `ActionPermit` → `perform`. A backend is only ever a `HostDesktopDriver`. It cannot propose, approve, retry, or choose a goal.
2. **No second agent.** No external planner, executor, or assessor runs inside a mission. LangGraph remains the only orchestrator.
3. **Out of process for third-party backends.** A backend such as NOCA's computer controller runs as the user's own separate install, on loopback, with a token limited to screen and pointer. Its terminal and browser services are never used, because they accept arbitrary commands.
4. **An action is valid only for the screen it was chosen on.**
   - 4a. *Implemented:* `HostActuator` refuses a target that differs from the last view shown to the model (`stale_element`).
   - 4b. *Later:* a frame also carries its capture time and the last action it reflects.
5. **An action has a receipt, and a receipt is not success.** A driver reports `dispatched`, `not_dispatched`, or `unknown`. After `unknown`, the runtime looks again and never repeats the action by itself. Verification stays separate, as in ADR 0012.
6. **Accessibility first, pixels second.** A node id is preferred. A grounded pixel is mapped to a node if one is there. If not, the action has no known target, and the existing classifier already treats it as external, so it needs approval.
7. **Speed comes from the loop, not from fewer checks.** See "Latency" below.
8. **Nothing is added to the protocol now.** The fields below have no caller until a native driver exists, and the first real driver may prove them wrong.

## The contract, area by area

| Area | Today | Change when the first native driver is built |
| --- | --- | --- |
| Capability discovery | `probe_browser`, visual readiness; none for the host | `HostDesktopDriver.describe()`: platform, display server, capture route, accessibility, scale factors, takeover support. Missing support means the tool is not offered |
| Screen capture | `capture_frame(exclude)` returns pixels, windows, and masks. `HostActuator` refuses a frame with an unmasked excluded window | None. The mask must be applied before the pixels leave the driver |
| Coordinates | Host actions use frame pixels. `desktop/grounding.py` maps `pixel`, `norm1`, and `norm1000` for the isolated desktop | Pass the frame's real size to `map_grounding`. Add `scale` and `origin` to `HostFrame` for scaled and secondary displays. Only the driver converts to device coordinates |
| Window and app context | `HostWindow`, front to back, with exclusions | None |
| Mouse and keyboard | `HostAction`: click, type, key, scroll, focus, wait | Add drag and double click only when a qualified task needs them |
| Action receipts | `perform_action` returns nothing | Return `ActionReceipt(action_id, status, dispatched_at)` |
| Observation freshness | Target compared between view, review, and execution | Add `captured_at` and `after_action_id` to `HostFrame` |
| Session lifecycle | `LiveSession` and `LiveSessionHandle` | None |
| Cancellation | Before each action; a running model call is discarded | The driver releases every held key and button in `close()`, including after a crash |
| User takeover | `detect_user_takeover()` before every input | The driver must tell its own input from the user's. A backend that cannot is limited to an isolated display |
| Backend health | Errors surface as `ToolError("desktop_error")` | `describe()` is checked again after an error. An unhealthy backend ends the session; there is no silent fallback to another one |
| Error recovery | The model sees a typed error and a new view | Same, plus the `unknown` rule in point 5 |
| Verification evidence | Live results are always `unverified` | Receipts and frame hashes become evidence for trusted acceptance contracts. The model's own claim never does |

## Backends

| Backend | Position |
| --- | --- |
| Registered tools | Unchanged, and still the first choice when a tool can do the job |
| Browser | Unchanged. DOM references beat pixels inside a browser |
| Isolated desktop (Xvfb worker) | Unchanged for now. It has its own observation and freshness code, which duplicates part of the host contract. Wrap it as a `HostDesktopDriver` after a native driver has proved the contract, not before |
| Native Linux, X11 | Candidate A. XTEST input, RandR geometry, AT-SPI nodes. Start on a dedicated test display |
| Native Linux, Wayland | Candidate B. The desktop portal (`RemoteDesktop`, `ScreenCast`) asks the user for consent. Research only until Gate 3 reports what the machine runs |
| NOCA computer controller | Candidate C. An optional adapter behind the same contract; X11 only. Conditional go in the assessment |
| macOS and Windows | Out of scope until Linux qualifies |

Gate 3 of the [EVO X3 runbook](../runbooks/evo-x3-qualification.md) decides between A, B, and C.

## Latency

Each step keeps the policy check, cancellation, and a fresh look at the target. In the order to try them:

1. **Do not call a model** for commands the fast path already handles.
2. **Reuse the prompt.** Keep the start of the prompt identical between turns so that llama.cpp or Ollama can reuse its cache. The current live prompt has not been measured for this.
3. **Send less.** Send only what changed since the last view, and smaller old screenshots.
4. **Ask for less.** A compact action schema with a grammar. This also cuts malformed calls.
5. **Wait for the screen, not the clock.** After an action, wait for a changed frame with a limit, then propose.
6. **Overlap safely.** Capture and hash the next frame while the model works. If the target changed, the proposal is refused under point 4.
7. **Several actions per call,** only when each is complete, checked on its own, and still matches the view. The first refusal drops the rest.

Not planned: acting on a partly generated answer. An approval is bound to the whole action, so half of a text field cannot be authorized. Speculative execution of side effects is also excluded.

## Alternatives rejected

- **Embedding NOCA's agent.** It duplicates orchestration, approvals, and state.
- **A new generic backend interface.** `HostDesktopDriver` already fits. The unused `ExecutionAdapter` protocol in `execution/base.py` should be removed when that file is next changed.
- **Implementing the new fields now.** They could only be tested against a fake written by the same author.

## Consequences

- A change in the target while a slow model thinks costs an extra turn instead of a wrong click.
- Comparing targets does not detect a change that keeps the same label, role, window, and position. Values are left out on purpose, because a clock or counter would block every action.
- NOCA can be tried or dropped without touching the runtime.

## Reconsider if

Gate 3 shows that no candidate can detect takeover or mask windows, or Gate 4 shows that policy checks, not the model, dominate latency.

## Outcome of Gate 3 (2026-12-31)

**Status of this section: proposed. The owner decides.** Evidence: `evals/results/evo-x3-gate-3.json`.

The EVO X3 runs GNOME Shell 50.1 on Wayland, with two 1920x1080 monitors at scale 1.0. Both portals answer (`RemoteDesktop` v2, `ScreenCast` v5), and so does the accessibility bus. No capture or input session was opened.

| Candidate | Result |
| --- | --- |
| A. X11 | Not a route to the main desktop: XTEST reaches X11 clients only. Usable on the isolated Xvfb display in our existing container |
| B. Wayland portal | The only supported route found to the main desktop. Untested. It delivers whole frames without a window list, so an excluded application cannot be masked in a full-screen capture |
| C. NOCA | Excluded on the main display, because it refuses Wayland |

**Proposal for Sprint 12:** build the first `HostDesktopDriver` against the isolated Xvfb display. It needs no system change, can be graded from application state, and cannot touch the operator's desktop. This moves the wrapping of that worker, planned above for after a native driver, to the front. Try the portal second, for single windows only and with the operator present.
