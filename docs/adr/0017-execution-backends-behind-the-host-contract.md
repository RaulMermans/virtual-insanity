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

## Update after Sprint 11.1 (2026-12-31)

**Status of this section: proposed. The owner decides.** Nothing here opened a capture or input session on the operator's desktop.

### What was checked

| Topic | Finding | Source |
| --- | --- | --- |
| Portals on this machine | `RemoteDesktop` v2, `ScreenCast` v5, `InputCapture` v1. Monitor, window, and virtual sources; keyboard, pointer, and touch | Read from D-Bus here |
| Versions | GNOME Shell 50.1, `xdg-desktop-portal` 1.21.1, libei 1.5.0, PipeWire 1.6.2, GTK 4.22.4 | Package list here |
| Input | `ConnectToEIS` is the recommended path. It works once per session, after `Start`. After that, input goes only through it | [RemoteDesktop portal](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.RemoteDesktop.html) |
| Coordinates | A stream has a `size` in compositor coordinates that may differ from its pixel size, so logical and pixel sizes must both be read. `mapping_id` (v5) links a stream to its input region. `position` exists for monitors only | [ScreenCast portal](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.ScreenCast.html) |
| Consent | The user picks the source in a system dialog. The default is not to remember it. A restore token works once | Same pages |
| Accessibility | Switched off in this session (`org.a11y.Status.IsEnabled` is false). GTK 4 does not provide screen positions on Wayland, only positions inside the window | D-Bus here; [Accerciser](https://gitlab.gnome.org/GNOME/accerciser/-/merge_requests/33) |
| `/dev/uinput` | Root only here. Using it needs a group or udev change and bypasses the portal's consent | File mode here |

### Backends looked at

| Backend | Position |
| --- | --- |
| [Freefall](../integrations/freefall-assessment.md) | Unchanged: experimental and replaceable. Not run |
| [portal-use](https://github.com/johnohhh1/portal_use) | Useful as a reading example: portal, PipeWire, and libei without root. Five commits and no release, so not a dependency |
| [computer-use-linux](https://github.com/agent-sh/computer-use-linux) | Not adopted. Its pointer path needs `/dev/uinput` or the portal, and targeting a window needs a GNOME Shell extension |

### Decision proposed

1. **First driver: the isolated display.** Done as `desktop/isolated_host.py`, driven by scripts only.
2. **First native driver: our own small adapter on the two portals**, with input through libei. No `uinput`, no Shell extension, no X11 route.
3. **Share one window, never the whole screen.** The contract requires excluded windows to be masked before pixels leave the driver, and a monitor stream has no window list to mask with. A window stream contains only the window the operator picked.
4. **Never store a restore token** until autonomy is qualified. Every session then starts with the operator's own click.
5. **Positions come from the window stream**, not from global accessibility positions. Turning accessibility on is the operator's choice.

### What the isolated driver taught us

- Everything above the driver can work in logical coordinates. One function in the driver converts to pixels. This held at 100%, 150%, and 200%.
- `ActionReceipt` as built has `performed`, `stopped`, and `failed`, plus both points and both frame hashes. Point 5 above asked for `unknown`; the isolated display never produced one, so it waits for the native driver.
- `xdotool mousemove --sync` hangs when the pointer is already on the target. The older isolated desktop had the same fault, so a second click in one place was never sent there.

### Open before a native driver may be qualified

- Revocation while an action is running, and how fast libei input stops.
- Telling the operator's input from our own on Wayland. `InputCapture` exists but was not tried.
- Fractional scaling and a second monitor. This machine runs both monitors at 100%.

## Update from Sprint 12 (2027-01-01): the portal route was tried

**Status of this section: evidence. Accepting the native driver stays with the owner.**

GNOME Shell 50.1, the version this machine runs, was started without a screen inside a container: no network, no capabilities, and no link to the operator's desktop. The system login service was a stand-in, and a script played the operator by clicking in the consent dialog. So this shows that the route works, not that it works on the real desktop.

| Question | Result at 100% | Detail |
| --- | --- | --- |
| Consent | Shown | No answer arrives until the operator acts. Cancel gives a refusal. "Share" stays disabled until a window is picked |
| Viewing without control | Shown | Interaction is a separate switch, off by default. With it off, the grant has no devices and the portal refuses input |
| Capture of one window | Shown | The picture held that window only; the rest was black |
| Pointer input | Shown, with a fault | A click reached the right button. The first click right after the dialog closed was accepted by the portal but never reached the application |
| Revocation by our side | Shown | Closing the session took 4 to 7 ms. Later input was refused |
| Revocation by the operator during an action | Not tested | |
| Scales 150% and 200% | Not shown | After the operator shared, no answer came within 28 seconds. The cause is unknown; the stand-in environment may be to blame |
| Keyboard, libei, a second monitor, telling the operator's input apart | Not tested | |

What this changes for a native driver:

1. **Sharing one window does not confine the pointer.** The portal moved the pointer to a place outside the shared window. The stream reported the size of the monitor (1280x800) although the window was smaller. The driver must find the window's real edges and refuse every point outside them. Keyboard input probably goes to whatever has focus; that was not tested.
2. **"Accepted" does not mean "arrived".** A receipt from the portal is not evidence. The effect has to be read from the screen or the application.
3. **The driver needs the position of each window in the stream.** The window was drawn with a margin, so window positions and stream positions differ.

The isolated display remains the only driver. A native driver stays unqualified until the rows marked "not shown" and "not tested" are settled.

## Update from Sprint 12.1 (2027-01-01): a driver for one shared window

**Status of this section: evidence. Accepting the native driver stays with the owner.**

`desktop/portal_host.py` implements `HostDesktopDriver` on the two portals. It is experimental, for scripts only, and has no default that reaches the operator's desktop. It was tested in GNOME Shell 50.1 without a screen, in a container without a network, where a script played the operator. Seven tests pass on the image built from `workers/desktop/Dockerfile.wayland`. It has not run on the real desktop.

| Question | Result | Detail |
| --- | --- | --- |
| Scales 100%, 150%, 200% | Shown | The Sprint 12 failure at 150% and 200% came from the stand-in operator, which missed its clicks. At 150% the stream has 2 pixels per unit, so the driver reads the factor from the stream and not from the display setting |
| Window edges | Shown | The driver refuses every point outside the shared window |
| Keyboard | Shown | Keys go to the window in focus, not to the shared window. The driver refuses input while another window is in front |
| Lost first event | Explained | The first event of each new device is accepted and lost. The driver sends a harmless movement and a Shift press first |
| Text that does not arrive | Shown | A character missing from the keyboard layout is lost without an error. The driver reads the field back and reports `text_not_entered` |
| Operator ends the sharing | Shown | Later input was refused after about 24 to 44 ms. Nothing was typed after that |
| Operator takes over | Shown | The compositor's idle monitor noticed 40 of 40 operator inputs (median 2 ms, at most 5 ms), with no false alarm in 80 inputs of our own |
| Two monitors | Partly shown | Works with the window on the first monitor. A window on the second one was not shown, because the stand-in operator aimed at the wrong screen |
| libei, monitors with different scales, the real desktop | Not tested | Input uses the portal's own `Notify` calls |

Consent is asked at every start, and no restore token is requested or stored.
