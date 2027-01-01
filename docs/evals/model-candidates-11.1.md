# Computer-use model candidates (Sprint 11.1)

**Nothing on this page was downloaded or run.** It supports the owner's decision on downloads. Facts come from the linked pages. Benchmark numbers are the publishers' own.

## Is a new model needed?

| Role | Current model | Gap |
| --- | --- | --- |
| Actor | `qwen3.6:35b`, 23.9 GB | See the Sprint 11.1 report. No gap that a download is known to fix |
| Grounding | `qwen2.5vl:7b`, 6 GB | Passed all 24 synthetic targets. Weak evidence: the pictures are drawn, not real applications |
| Verifier | none | Not needed. Screen checks by the runtime are exact and free |

## Candidates

| Model | Role to test | License | Smallest useful download | Runs here? | Unknown |
| --- | --- | --- | --- | --- | --- |
| [Holo 3.1 35B-A3B](https://huggingface.co/Hcompany/Holo-3.1-35B-A3B-GGUF) | Actor trained for computer use | Apache 2.0 | 21.3 GB, Q4_K_M | Likely: same `qwen35moe` architecture that already runs on this GPU | Whether the vision file is included; coordinate format |
| [Qwen3-VL 8B](https://ollama.com/library/qwen3-vl/tags) | Newer grounding model, also calls tools | Not stated on the Ollama page | 6.2 GB | Likely: in the Ollama library | Coordinate format; license |
| [MAI-UI 8B](https://huggingface.co/Tongyi-MAI/MAI-UI-8B) | Grounding | Apache 2.0 | Not stated; only third-party GGUF files | Unknown | Trained for phones; no desktop result published |
| [Nemotron 3 Nano Omni 30B](https://huggingface.co/nvidia/Nemotron-3-Nano-Omni-30B-A3B-Reasoning-BF16) | Actor | NVIDIA Open Model Agreement | Third-party GGUF, size not checked | Unknown: hybrid Mamba architecture, not tried on this GPU | Tool calling in Ollama |

Already installed by the HALO project, so no download is needed: `hf-nemotron-labs-cascade-3-30b-a3b-q4_k_m` (24.7 GB, hybrid Mamba, text and tool calling, no pictures). It was not run as an actor: the owner parked it during Sprint 11.1, so it has no result here.

H Company also lists a newer Holo 4 family. Its pages were not read.

"Likely" is not verified. Before any download, one command must confirm the exact file list, the vision file, and the license text.

## Download request, in order

1. **Qwen3-VL 8B, 6.2 GB.** Only when real application screenshots show that `qwen2.5vl:7b` is not good enough.
2. **Holo 3.1 35B-A3B Q4, 21.3 GB.** Only if the actor must read pictures itself. It would replace two models with one.

**Recommendation: download nothing now.** Neither would remove a current blocker. Both together are 27.5 GB, not the 65 GB estimated earlier.
