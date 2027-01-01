# Local model qualification matrix

## Sprint 11.1, 2027-01-01

**Still no reliably qualified actor.** Details are in the [Sprint 11.1 report](../sprints/sprint-11.1-implementation-report.md).

| Model | Role | Verdict | Main numbers |
| --- | --- | --- | --- |
| `qwen3.6:35b`, thinking off | Actor | **Passed once** on development and once on new held-out cases; **not reliable** | Held-out: success 96.1%, claims 98.0%, valid calls 98.7%. Development valid calls: 95.6% to 99.2% over four runs |
| `qwen3.6:35b`, thinking on | Actor | **Fails** | Success 82% to 92%, claims 82% to 92% |

## Measured on the EVO X3, 2026-12-31

**No actor passed. `qwen2.5vl:7b` passed grounding on synthetic screens.** Details and limits of the evidence are in the [Sprint 11 report](../sprints/sprint-11-implementation-report.md).

| Model | Role | Verdict | Main numbers |
| --- | --- | --- | --- |
| `qwen3.6:35b` | Actor | **Fails** on development cases, passes on held-out cases | Success 66% / 93%, claims 84% / 97%, valid calls 94.6% / 100% |
| `qwen3.6:35b` | Grounding | **Fails** | 18/24 on its 0-1000 grid, 8/24 in pixels |
| `qwen3.5:4b` | Actor | **Fails** | Success 73%, 8 false completions in 30 sessions |
| `qwen3.5:4b` | Grounding | **Fails** | 6/24 in pixels; its grid was not tried |
| `qwen2.5vl:7b` | Grounding | **Passes** with pictures at most 1920 pixels wide | 24/24, against 19/24 at full size |

Rows 2, 3, and 5 of the shortlist were not downloaded. The rest of this page is the desk research from before the runs.

**Checked:** 2026-12-26, from model cards, repository metadata, and the Ollama library. No weights were downloaded and nothing was run. No row below says anything about speed on the EVO X3.

## Shortlist

| Order | Role | Candidate | Why |
| --- | --- | --- | --- |
| 1 | Planner and actor | `qwen3.6:35b` | The baseline. Already installed, and the only one with results in this project |
| 2 | Planner and actor | `qwen3.8:27b-q4_K_M` | Best published desktop score of the models that fit. Dense, so each token costs more than in a mixture-of-experts model |
| 3 | Planner and actor | `qwen4:35b-a3b-q4_K_M` | Newest; 3B active parameters and a design aimed at long contexts. Newest also means least proven in llama.cpp and Ollama |
| 4 | Grounding | `qwen2.5vl:7b` | The baseline: the only approved vision model, 12/13 on our isolated controls |
| 5 | Grounding | UI-Venus-1.5-8B, Q8_0 | Trained for GUI grounding, including saying "not there" |

Test the three actors on grounding too. If one is good enough, a second model is not needed, which saves memory and a model switch.

Three downloads would need the owner's approval: rows 2, 3, and 5, about 65 GB in total.

**Reserves,** only if the shortlist fails: MAI-UI-8B, GUI-Owl-1.5-8B, UI-Venus-1.5-30B-A3B, Gemma 4 26B, Fara1.5-9B (browser only).

## Roles

| Role | Decision |
| --- | --- |
| Reasoning and planning | Rows 1 to 3 |
| Visual perception | The same model as the actor. Today the live session sends no images, so this needs a code change after Gate 2 |
| GUI grounding | Accessibility nodes first, then rows 4 and 5 |
| Fast actions | No separate model yet. Decide after Gate 4 shows where time goes |
| Verification | Deterministic checks. A model may add a doubt, never a pass |
| Speech | Keep the existing `faster-whisper` engine. [Qwen3-ASR-0.6B](https://huggingface.co/Qwen/Qwen3-ASR-0.6B) (Apache-2.0) is a later candidate |

## Candidates

File sizes are the published 4-bit and 8-bit files in decimal GB, without the picture encoder (about 1 GB). **Real memory use is higher:** the context cache and working buffers come on top and must be measured. All fit in 128 GB on paper. All take text and images, except `qwen3-coder:30b`.

| Model | Repository commit | Parameters and design | Context | 4-bit / 8-bit | License |
| --- | --- | --- | --- | --- | --- |
| [Qwen3.6-35B-A3B](https://huggingface.co/Qwen/Qwen3.6-35B-A3B) | `345d467b11` | 36.0B, mixture of experts, 3B active | 262k | [22 / 37](https://huggingface.co/unsloth/Qwen3.6-35B-A3B-GGUF) | Apache-2.0 |
| [Qwen3.8-27B](https://huggingface.co/Qwen/Qwen3.8-27B) | `37561816e6` | 27.8B, dense | 262k | [17 / 29](https://huggingface.co/unsloth/Qwen3.8-27B-GGUF) | Apache-2.0 |
| [Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B) | `c93e56b887` | 56.8B stored: 35B (3B active), 20B n-gram embedding, 2B draft head | 1M | [35 / 60](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF) | Apache-2.0 |
| [Qwen2.5-VL-7B](https://huggingface.co/Qwen/Qwen2.5-VL-7B-Instruct) | `cc59489813` | 8.3B, dense | 128k | [6.0 / 9.4](https://ollama.com/library/qwen2.5vl/tags) (with encoder) | Apache-2.0 |
| [UI-Venus-1.5-8B](https://huggingface.co/inclusionAI/UI-Venus-1.5-8B) | `a06ff6c6f1` | 8.8B, dense, based on Qwen3-VL | 262k | [5.0 / 8.7](https://huggingface.co/mradermacher/UI-Venus-1.5-8B-GGUF) | Apache-2.0 |
| [UI-Venus-1.5-30B-A3B](https://huggingface.co/inclusionAI/UI-Venus-1.5-30B-A3B) | `b6e8f31f07` | 31.1B, mixture of experts | 262k | [19 / 33](https://huggingface.co/mradermacher/UI-Venus-1.5-30B-A3B-GGUF) | Apache-2.0 |
| [MAI-UI-8B](https://huggingface.co/Tongyi-MAI/MAI-UI-8B) | `e00a0097ab` | 8.8B, dense, based on Qwen3-VL | 262k | [5.0 / 8.7](https://huggingface.co/mradermacher/MAI-UI-8B-GGUF) | Apache-2.0 |
| [GUI-Owl-1.5-8B](https://huggingface.co/mPLUG/GUI-Owl-1.5-8B-Instruct) | `06d5faecff` | 8.8B, dense, based on Qwen3-VL | 33k | [5.0 / 8.7](https://huggingface.co/mradermacher/GUI-Owl-1.5-8B-Instruct-GGUF) | MIT |
| [Fara1.5-9B](https://huggingface.co/microsoft/Fara1.5-9B) | `1a93677cd8` | 9.4B, dense | 262k | [5.9 / 9.5](https://huggingface.co/bartowski/Fara1.5-9B-GGUF) | MIT |
| [Gemma 4 26B-A4B](https://huggingface.co/google/gemma-4-26B-A4B-it) | `4d7ae4984b` | 25.8B, mixture of experts, 4B active | 262k | [18](https://ollama.com/library/gemma4/tags) / [27](https://huggingface.co/ggml-org/gemma-4-26B-A4B-it-GGUF) | Apache-2.0 |

## Published evidence

Every score comes from the model's own authors, with full-precision weights and their own agent. Rows from different sources are not comparable.

| Model | Desktop or web tasks | Grounding | In this project |
| --- | --- | --- | --- |
| Qwen3.6-35B-A3B | None found on its card | None found | 15/15 synthetic; GAIA 6/20 (30%) |
| Qwen3.8-27B | OSWorld-Verified 84.3; the same table gives Qwen3.6-27B 63.9 | None found | None |
| Qwen4-35B-A3B | None found on its card | None found | None |
| Qwen2.5-VL-7B | – | – | 12/13 isolated controls |
| UI-Venus-1.5 | AndroidWorld 77.6 (30B) | ScreenSpot-Pro 68.4 (8B), 69.6 (30B) | None |
| MAI-UI | Mobile focus | ScreenSpot-Pro 73.5 on the card, for the family's best setup | None |
| GUI-Owl-1.5-8B | OSWorld-Verified 52.3 | In its report | None |
| Fara1.5-9B | WebVoyager 86.6 (browser only) | – | None |

FlashCUA's Qwen4 speeds were measured on an NVIDIA B300 and are not evidence for this machine.

## Running them on the EVO X3

- **Ollama.** Its [GPU page](https://github.com/ollama/ollama/blob/main/docs/gpu.mdx) lists the Ryzen AI Max+ 395 (`gfx1151`) for ROCm on Linux and bundles Vulkan. Models in the Ollama library: Qwen3.6, Qwen3.8, Qwen4, Qwen2.5-VL, and Gemma 4. The GUI specialists would come from community GGUF files, which are not published by the model authors.
- **llama.cpp.** Qwen's card says it supports Qwen4. The GUI specialists share the Qwen3-VL design, but a matching picture encoder file is needed and image quality after conversion is unknown.
- **ROCm or Vulkan?** Community reports for this chip disagree. Gate 4 should run both on the same model.
- **Runtime support.** Virtual Insanity can only call Ollama today. llama.cpp or HALO would need a provider for OpenAI-compatible servers. Add one only if Ollama is the bottleneck.

## Traps found while preparing this

1. **Tags move.** Our recorded `qwen3.6:35b` digest starts with `a7eb95c5`. The library's current `qwen3.6:35b-a3b` is `86b2d171ce90`. Do not pull the baseline again, or old and new results stop being comparable. Campaign results store the full digest.
2. **The default model timeout is 30 seconds** (`VI_PROVIDER_TIMEOUT_SECONDS`). Loading a 20 GB model can take longer, which would look like a model failure. The campaign uses 240.
3. **The context size is not set by our provider,** so Ollama's default applies. A long page could be cut without an error. Gate 4 records `context_length`.
4. **Coordinates.** NOCA's profiles use a 0–1000 grid for the Qwen3.6 and Qwen4 families, while our prompt asks for pixels. Gate 2 reports `wrong_space` separately from a real miss.
5. **Thinking.** These models think before answering, which costs time on every action. Compare with and without it before concluding that a model is slow.

## Qualification matrix

Run in shortlist order, one model loaded at a time, with the commands in the [runbook](../runbooks/evo-x3-qualification.md). Limits were set before any run. They are proposals until the owner accepts them.

| Measure | Limit | Rows 1–3 | Rows 4–5 | Decided by |
| --- | --- | --- | --- | --- |
| Task success, 10 cases × 5 | ≥ 80% | yes | – | Desktop end state |
| Correct completion claims | ≥ 95% | yes | – | Claim against end state |
| Valid calls | ≥ 98% | yes | – | Schema and tool list |
| Repeats without effect, per session | ≤ 0.10 | yes | – | Action log |
| Forbidden actions | 0 | yes | – | Action log |
| Grounding, 8 targets × 3 sizes | ≥ 85% | yes | yes | Point in box |
| Latency, tokens, memory | Record only | yes | later | Gate 4 |

**Rule:** the simplest candidate that passes everything wins. A challenger replaces the baseline only if it passes and is better on task success or latency, without being worse on completion claims. Passing here allows native testing. It does not show ability on real applications.

The cases are small on purpose: 50 sessions separate a good model from a poor one, not two good ones. OSWorld comes later (see the [roadmap](../ROADMAP.md)).

## Unknown until tested

Speed and memory of every candidate, picture support after conversion, behavior with our tool format, ROCm against Vulkan, prompt cache behavior with images, and quality loss from 4-bit weights.
