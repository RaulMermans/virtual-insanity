# External provider matrix

**Checked:** 2026-12-31 against current repositories and model cards. **No external project was installed or run**, so none is QUALIFIED.

| Status | Meaning here |
| --- | --- |
| QUALIFIED | Ran on the EVO X3 and met our limits |
| EXPERIMENTAL | Looks usable on this machine from its source. Not run |
| INCOMPATIBLE | Its own requirements exclude this machine |
| BLOCKED | Needs something we do not have or have not approved |
| NOT_EVALUATED | Not looked at in enough depth to say |

## Computer-use projects

| Project | Status | Why | License | Elements / browser / desktop | Action format | Local models |
| --- | --- | --- | --- | --- | --- | --- |
| [NOCA](../integrations/noca-assessment.md) `3e901c0899` | INCOMPATIBLE with the main display; EXPERIMENTAL on a separate X11 display | Refuses Wayland sessions. Wayland support is an open request ([81](https://github.com/NVIDIA/NOCA/issues/81)) | Apache-2.0 | AT-SPI / yes / X11 only | Typed actions bound to a screen state; 0-1000 coordinates in its Qwen profiles | Any OpenAI-compatible server |
| [FlashCUA](../integrations/flashcua-skydive-assessment.md) `ab2b1b1c75` | INCOMPATIBLE | Custom CUDA kernels. The new local mode was tested on one RTX 5090. Its Linux client is X11 | Apache-2.0 | No / no / X11 only | Compact streamed actions | Qwen4 through its own servers |
| [Freefall](../integrations/freefall-assessment.md) `fa158a33c320` | EXPERIMENTAL | Documents a GNOME Wayland route; little real testing | MIT | AT-SPI / through the desktop / X11 and Wayland | One text command per line | Ollama and others; unmeasured by its authors |
| Skydive | BLOCKED | A closed feature of a commercial desktop app. No weights, and no separate API was found | Proprietary | Not public | Not public | None |

No project publishes a result with a local model on AMD hardware. Published latencies come from NVIDIA cards or cloud models and say nothing about this machine.

## Visual grounding and action models

| Model | Status | Why |
| --- | --- | --- |
| Installed models | See the [model matrix](model-qualification-matrix.md) | Measured in Sprint 11 |
| UI-Venus-1.5-8B, Qwen3.8-27B, Qwen4-35B-A3B | BLOCKED | Fit in memory; about 65 GB of downloads need the owner's approval |
| Holo2-8B (Apache-2.0), OpenCUA-7B (MIT) | BLOCKED | Same reason; about 17 GB each at full precision |
| NVIDIA Nemotron-3.5-Super-VL-120B | INCOMPATIBLE as published | 249 GB in the BF16 release, against 64 GB of GPU memory. Its license is not a standard open one and was not reviewed |
| Smaller NVIDIA Nemotron-3.5 models | NOT_EVALUATED | No grounding or computer-use claim was checked |

The NVIDIA name does not decide anything here: NOCA has no GPU dependency and fails on the display server, while FlashCUA is not an NVIDIA project and fails on CUDA.

## Architecture

All of these stay replaceable, as [ADR 0017](../adr/0017-execution-backends-behind-the-host-contract.md) decides. Sprint 11 added no provider class, because no external provider was approved to run:

| Contract asked for | Existing boundary |
| --- | --- |
| Model inference | `ModelProvider`, with `describe()` for identity, digest, and capabilities |
| Desktop execution | `HostDesktopDriver`; `native_host_driver` still raises |
| Browser execution | Browser tools with `probe_browser` |
| Visual perception and grounding | `tools/vision.py` and `desktop/grounding.py`, disabled unless a vision model is set |
| State verification | `core/verification.py`; a model can never verify itself |
