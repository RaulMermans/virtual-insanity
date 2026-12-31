# FlashCUA and Skydive: lessons for a fast local loop

- **Assessed:** 2026-12-26, from source and public pages. Nothing was installed or run.
- **FlashCUA:** [Pranjal2041/FlashCUA](https://github.com/Pranjal2041/FlashCUA) at [`963db43`](https://github.com/Pranjal2041/FlashCUA/tree/963db43d376a270ca5e14d1bdd87da684d288d15) (2026-12-24), Apache-2.0, from Carnegie Mellon University.
- **Skydive:** proprietary. Only [public statements](https://openai.com/index/meet-skydive/) and the [system card addendum](https://deploymentsafety.openai.com/gpt-6-1-terra/skydive) are used, read through search excerpts.

## Update, 2026-12-31

At `ab2b1b1c75` FlashCUA documents a local Linux mode without vLLM. It uses a forked inference server and was tested on one RTX 5090, so it still needs CUDA and does not run on the EVO X3. Its Linux client is X11 only. The verdict is unchanged.

## Verdict

**Adopt the techniques that work on any server. Do not adopt the stack.** FlashCUA depends on a patched vLLM, custom CUDA kernels, and one NVIDIA B300 or B200. None of its times can be applied to the EVO X3, and none are used as targets here.

FlashCUA also has no policy, approval, or takeover layer. It is research code for a benchmark setting, and adding those layers is our part of the work.

## Reported results, for context only

FlashCUA reports 219 ms per target in an aim trainer with Qwen4-35B-A3B on a B300, and 504 ms for Skydive. It also breaks down where time goes: about 47% waiting for applications, 45% useful work, and 8% repeated actions. The breakdown matters more to us than the speed: **more than half of the time was not inference that a faster model would fix.**

## Techniques

| Technique | What it does | For us |
| --- | --- | --- |
| Compact action encoding | A few tokens per action instead of a JSON object | **Adopt after measurement**, through a grammar or JSON schema |
| Differential screenshots | Sends only changed tiles | **Adopt in part.** Detecting a change is easy. Partial images need a model trained or prompted for them |
| Asynchronous capture | Capture never waits for the model | **Adopt** with a native driver |
| Overlapping inference and execution | Runs each action as soon as it is complete in the stream | **Limited.** A complete action can be checked and run. A partial one cannot |
| Reuse of visual context | The start of the prompt never changes, so the server's cache holds; old screenshots shrink | **Adopt.** llama.cpp documents [prompt reuse](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md); whether it works with images for our models must be measured |
| Fewer action tokens | Native coordinates. Converting between coordinate systems cost the model hundreds of thinking tokens per click | **Adopt.** Ask each model for its own coordinate system. The Gate 2 grader reports `wrong_space` for this |
| Latency measurement | Stage timings, frame ages | **Adopt.** Gate 4 records them |
| Environment synchronization | Every frame says when it was taken and which action it includes | **Adopt.** ADR 0017, point 4b |
| Avoiding repeated and premature actions | Repeated clicks came from not telling the model how old the screenshot was. The prompt says to wait before trying again, and bad output is reported back | **Adopt.** The Gate 2 grader counts repeats |
| Speculative decoding (MTP) | Drafts several tokens at once with a custom kernel | **Only through llama.cpp**, which documents draft modes. Unmeasured on this GPU |
| Prefill before the instruction, 10 frames per second, patched vLLM | Hides latency with constant GPU work | **Not adopted.** Special hardware, constant power use |
| QUIC transport, HEVC video | Remote desktop over a network | **Not relevant.** Everything is on one machine |

## What Skydive shows publicly

- The user always wins: moving the mouse takes control, and pressing Escape twice stops the session. We have both.
- It pauses before actions such as sending or deleting. We do too, by classifying the target.
- A fast safety check runs before actions, and a slower one runs when needed. Our check is deterministic and local. A model-based monitor could be added later, but only to block, never to allow.

Claims about its internal video pipeline and exact speed-up come from third parties and are not relied on.

## Proposed architecture

One loop, with the checks kept on the path of every action:

```text
capture ──► changed? ──► view (node list, then pixels) ──► model
   ▲                                                         │ complete action only
   │                                                         ▼
 wait for a changed frame ◄── receipt ◄── perform ◄── permit ◄── decide ◄── same target as viewed?
```

| Requirement | How it survives a faster loop |
| --- | --- |
| Policy | Runs per action, in process, on typed data. It is not on the slow path |
| Confirmation | The permit is bound to the complete action and its target |
| Cancellation | Checked before every action. A running model call is discarded |
| Verification | Uses the desktop's state, never the model's claim |

The order of work is in ADR 0017 under "Latency". Each step needs a before-and-after measurement at Gate 4, and stays only if it helps on the EVO X3.

## Open questions

- Whether the server's prompt cache works with image input for the shortlisted models.
- Whether a grammar slows generation or lowers accuracy with thinking models.
- How long real applications take to settle on the target.
