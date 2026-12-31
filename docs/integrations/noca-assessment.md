# NVIDIA NOCA assessment

- **Assessed:** 2026-12-26, by reading the source. NOCA was not installed, run, or activated.
- **Version:** [NVIDIA/NOCA](https://github.com/NVIDIA/NOCA) at [`0807956`](https://github.com/NVIDIA/NOCA/tree/0807956d52a0da2664259973ceb5d1e9122dd00f) (2026-12-23, tag v0.0.2).
- **Paper:** [arXiv 2612.29645](https://arxiv.org/abs/2612.29645). Abstract, limitations, and result tables were read.

## Update, 2026-12-31

Checked again at `3e901c0899` after probing the EVO X3. The machine runs GNOME 50 on Wayland, and NOCA still refuses Wayland sessions ([issue 81](https://github.com/NVIDIA/NOCA/issues/81) is open). Condition 1 below therefore fails for the user's own display. A separate X11 display remains possible. No other finding was rechecked.

## Verdict

| Approach | Decision |
| --- | --- |
| Use NOCA as the runtime | **No-go** |
| Copy selected controller code into this repository | **No-go** |
| Use it as an architectural reference | **Go, now.** It costs nothing and shaped [ADR 0017](../adr/0017-execution-backends-behind-the-host-contract.md) |
| Optional adapter to the standalone computer controller | **Conditional go**, decided at Gate 3 on the EVO X3. No code now |

NOCA is good engineering for the layer this project lacks: reliable input and capture on a real desktop. Its agent layer duplicates what already exists here, and its safety model assumes a dedicated machine rather than the user's own desktop.

## Findings

**1. Architecture and lifecycle.** A Go command line, a Python agent (Pydantic AI, SQLite state), and three FastAPI services: computer, browser, terminal. A mission can be planning, running, paused, awaiting input, interrupted, succeeded, failed, or stopped. See [`docs/architecture.md`](https://github.com/NVIDIA/NOCA/blob/0807956d52a0da2664259973ceb5d1e9122dd00f/docs/architecture.md).

**2. Planner, executor, assessor.** The assessor uses the planner's model and decides completion, so an executor cannot declare its own success. The paper notes the limit: the runtime checks that a requirement cites a recorded observation, not that the observation supports it. Our rule is stricter: only a trusted oracle can verify.

**3. Controllers.** Each runs alone, without the agent, the CLI, OpenShell, or a model.

- *Computer:* actions are bound to a `state_id` with an expiry, checked for focus and occlusion, and reported as dispatched, not dispatched, or unknown. It tracks held keys and waits for the screen to change.
- *Browser:* its launch arguments include `--no-sandbox`.
- *Terminal:* arbitrary shell.

**4. OpenShell.** Managed sandboxes need OpenShell v0.1.4, Docker, and Cosign. The requirements state that, with current packages, a Linux operator cannot complete managed deployment to a Linux target ([`requirements.mdx`](https://github.com/NVIDIA/NOCA/blob/0807956d52a0da2664259973ceb5d1e9122dd00f/hosted_docs/docs/quickstart/requirements.mdx)). Standalone controllers are not affected.

**5–6. Native Linux, X11, Wayland.** X11 only: XTEST, RandR, XFixes, window-manager hints, and AT-SPI. Wayland is refused with `wayland_backend_unavailable`, even when XWayland is present ([`linux-visual-adapter.md`](https://github.com/NVIDIA/NOCA/blob/0807956d52a0da2664259973ceb5d1e9122dd00f/controllers/computer_controller/docs/linux-visual-adapter.md)). GNOME 50 on Ubuntu 26.04 [no longer has an X11 session](https://linuxconfig.org/wayland-display-server-guide-on-ubuntu-26-04) (secondary source), so this may exclude the default desktop of the EVO X3.

**7–8. AMD and CUDA.** No CUDA or GPU dependency was found in the agent or controllers. Models are reached over HTTP. Nothing suggests that AMD is a problem, but upstream does not claim to have tested it.

**9–10. Local inference.** Any OpenAI-compatible server can be used through a `local` provider with a base URL; the documentation names Ollama, vLLM, and LM Studio. llama.cpp's server speaks the same protocol but is not named.

**11. Models and action format.** Ready-made profiles exist for Qwen3.6-35B-A3B, Qwen4-35B-A3B, Qwen3.6-27B, Gemma 4 31B, and others. The Qwen profiles use 0–1000 coordinates and flat actions. That is useful evidence for our own prompts, which currently ask for pixels.

**12. Coordinates.** Physical pixels with a declared scale of 1.0, origins relative to the primary display (they can be negative), and an explicit capture-to-desktop transform.

**13. Interruption and recovery.** After a crash, uncertain actions are reconciled instead of repeated, and earlier approvals are dropped. We should do the same.

**14. Permissions and credentials.** Tokens have scopes and TLS is mandatory. The paper says that approvals are "oversight, not a security boundary", and that it did not measure how often screen content misleads the agent. Three gaps matter on a personal desktop:

- The default listener is `0.0.0.0` ([`configuration.md`](https://github.com/NVIDIA/NOCA/blob/0807956d52a0da2664259973ceb5d1e9122dd00f/controllers/docs/configuration.md)).
- "Separate controller processes and human input are not coordinated" ([README](https://github.com/NVIDIA/NOCA/blob/0807956d52a0da2664259973ceb5d1e9122dd00f/controllers/computer_controller/README.md)). There is no user-takeover detection.
- No application exclusion or masking. Screenshots include whatever is visible.

**15. Licensing.** NVIDIA's code is Apache-2.0. The dependency inventory lists GPL and LGPL packages (MouseInfo through PyAutoGUI, python-xlib, PyGObject), and [`OPEN_SOURCE_CHECKLIST.md`](https://github.com/NVIDIA/NOCA/blob/0807956d52a0da2664259973ceb5d1e9122dd00f/OPEN_SOURCE_CHECKLIST.md) still has open legal items. Talking to a copy the user installs avoids redistributing it. This is an engineering reading, not legal advice.

## Comparison

| | Direct runtime | Reuse controller code | External adapter | Reference only |
| --- | --- | --- | --- | --- |
| Integration work | Very high: two agents, two stores, two approval models | High: about 31,600 lines of computer-controller code to track | Moderate: one `HostDesktopDriver` over HTTPS | None |
| Dependencies here | Go, Pydantic AI, FastAPI, optionally OpenShell and Docker | PyAutoGUI, python-xlib, PyGObject | None beyond an HTTP client | None |
| Security | Weakest: a second policy and a terminal | Our policy, but their input code in our process | Our policy; a local service that must be bound, scoped, and masked | Unchanged |
| Maintenance | Follows an experimental toolkit at v0.0.2 | A fork | A pinned version, removable | None |
| Portability | Their matrix | X11 only | X11 only | Any |
| Expected benefit | Low: we already have an agent | Tested input handling | Tested input handling, sooner than our own | Better contracts |
| Evidence | Self-reported: 90.8% mean partial credit on OSWorld 1.0. The runs we found use frontier cloud models; no local-model result was found | Source and tests | Source and tests; not run here | Source |
| Open hardware questions | All of them | X11 on the EVO X3 | X11 on the EVO X3, latency over HTTPS | None |

## Conditions for the adapter

All must hold at Gate 3:

1. The EVO X3 has a usable X11 session, or a nested or virtual test display is accepted as the target.
2. Upstream's read-only smoke test passes on that display.
3. The service listens on `127.0.0.1` with a token limited to observation and pointer or keyboard input.
4. The adapter masks excluded windows before any pixel reaches a model or a file.
5. User takeover is detected separately, or the adapter is refused on the user's own display.
6. It beats a small native X11 driver on reliability or effort. If the native driver is good enough, drop this option.

## What we adopt as ideas

- Actions bound to an observation. The audit found our own gap here and fixed it.
- "Dispatched" is not "succeeded", and "unknown" is never retried blindly.
- Releasing held keys after a failure.
- Waiting for the screen to change instead of sleeping.
- Dropping approvals after a restart.

## Open questions

- Behavior on AMD graphics, on XWayland-only systems, and under Ubuntu 26.04.
- Round-trip latency of the HTTPS controller on the target.
- The outcome of upstream's open licensing review.
