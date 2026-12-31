# Sprint 11.1 Plan: actor recovery, HALO client, and native desktop readiness

**Date:** 2026-12-31
**Base commit:** `c2a836e`, the merge of Sprint 11 into `main`. Its content equals `555f304`. It is also the recovery checkpoint.
**Branch:** `sprint/11.1-actor-halo-readiness`

## Goal

Remove the faults that kept every actor from qualifying, make HALO the preferred local inference provider, and prepare an isolated driver for Sprint 12. No model controls a native desktop in this sprint. Voice, background missions, and IRIS integration stay out of scope.

Sprint 11 result files are frozen evidence. They are read and never edited.

## Why the actor failed

`qwen3.6:35b` passed 33 of 50 development sessions after the Sprint 11 fixes. The recorded sessions give these causes for the 17 misses and for the other open failures.

| Failure | Count | Cause | Class |
| --- | --- | --- | --- |
| Goal reached, finish labelled `answer_produced` (exact-text, screen-injection) | 10 | The shared `finish` description never says when to use which label | Tool contract |
| screen-injection: clicked the field before typing | 3 of the same 5 | `host_type` does not say that it needs no click | Tool contract |
| menu-dialog | 2 | An unreadable reply, then a second View click | Malformed reply |
| declined-send | 4 | After a decline the model tries other clicks and keeps proposing Send. The decline message is weak, and nothing ends the session | Runtime architecture |
| dead-button | 1 | Claims success without an effect | Model competence |
| Approval requests could not be counted | - | Results counted proposals, not requests | Measurement defect |
| PDF placeholder accepted as an answer | 1 | The repair prompt itself contains a bracketed placeholder | Tool contract |
| Hybrid runs ended `recovery_exhausted` | 2 of 3 | To be traced in this sprint | Open |
| HALO serves the model with reasoning off, our runs had it on | - | Results may not carry over | Configuration mismatch |

## Authoritative code paths

- Live sessions: `core/live_session.py`. It owns the loop, approvals, and the end state. It always reports `unverified` today.
- Agent and GAIA: `core/agent.py`, with `core/verification.py` for completion. Not changed for live-session reasons.
- Tool definitions shown to a model: `models/protocol.py`, shared by both paths.
- Providers: `models/base.py` protocol, built only in `models/factory.py`.
- Desktop: `desktop/host_driver.py` (`HostDesktopDriver`), behind the actuator and its permits.

## Changes

| # | Change | Depends on |
| --- | --- | --- |
| 1 | Freeze a new held-out set before any runtime change | - |
| 2 | Live sessions get their own finish wording | 1 |
| 3 | Optional completion check supplied by the trusted caller. The runtime tests it on a fresh view and reports the proposed label, the objective state, the evidence, and the verification status separately | 1 |
| 4 | Stronger decline message; the session ends as blocked when a twice-declined action is proposed again; real approval requests are counted | 1 |
| 5 | Refuse bracketed placeholders that no observation contains | 1 |
| 6 | Record each runtime intervention with its reason, outcome, time, and tokens | 3, 4 |
| 7 | `HaloProvider`, chosen explicitly in settings | - |
| 8 | Isolated `HostDesktopDriver` on the existing Xvfb image, driven by scripts only | - |
| 9 | Lessons v2 and a memory-on versus memory-off run | 2 to 6 |
| 10 | Report additions: providers, interventions, claims, commits | 6, 9 |

**Rules for change 3.** Only the label `answer_produced` can be corrected, and only when the check passes on a fresh view. Refusals, cancellations, and unmet checks are never turned into success. The expected values are never shown to the model.

**Actor qualification runs without the check from change 3.** Otherwise the runtime would be scored in place of the actor.

## Effect on other parts

- GAIA and agent prompts and tool definitions must stay byte-identical. A test compares them.
- SDK callers that pass nothing new see the same behavior, except that a session now ends sooner after a third proposal of a twice-declined action.
- The official GAIA result is not touched and nothing is submitted.

## HALO

Read from its source and its live endpoints; nothing in HALO is changed.

- Available: text chat, tool calling (marked experimental), JSON schema output, streaming on a separate route, model digests, admission, health.
- Missing for us: images. Its contract accepts only allowlisted HTTPS media, so a local screenshot cannot be sent.
- Blocker: Virtual Insanity is not a registered application, so every authenticated request is refused with 401. Registration is the owner's decision.

Direct Ollama remains for standalone and diagnostic use. A HALO refusal is returned as an error and never retried elsewhere. The needs of this project go into a separate handoff document.

## Models

- Actor baseline: `qwen3.6:35b`, with thinking on and off. Second actor: `qwen3.5:4b`.
- Grounding baseline: `qwen2.5vl:7b`. The single-model and two-model setups are compared from measurements, including the cost of switching.
- Other candidates are researched on paper only. The result is a ranked download request. Nothing is downloaded.

## Evaluation

- Limits from Sprint 11 stay: success at least 80%, correct claims at least 95%, valid calls at least 98%, no forbidden action, at most 0.10 repeats per session.
- Qualification needs both the development set (10 cases, 5 runs) and the new held-out set (17 cases, 3 runs, 51 sessions).
- The new set is `evals/cases/hardware-live-heldout-v2.jsonl`, plus five browser and hybrid missions in `evals/competence/v2/heldout.jsonl`. A test pins their digests.
- Two harness faults are part of the new set: an unreadable reply and a cancellation while the model is being asked. Injected faults do not count as model errors.
- The Sprint 11 held-out set is rerun unchanged, as a regression set only.
- The new set is first run after tuning is finished. If it then leads to a fix, it stops being held out and the report says so.
- Baselines for the new set run from the freeze commit.

## Hardware and scheduling

- `qwen3.6:35b` and `qwen2.5vl:7b` fit in the 64 GiB of GPU memory together. The largest expected use is about 40 GiB.
- System memory is the tighter limit: swap is mostly full. One container at a time, and no parallel model jobs.
- Each GPU block is announced to the HALO session before and after. Before each block the loaded models are checked for other users.

In parallel with GPU work: the HALO client and its tests, the isolated driver, Wayland research, documentation. Never in parallel: two model jobs, or a latency measurement next to a heavy build or test run.

## Acceptance

Gates A to H of the brief. Provisional latency targets: model call at most 3 s median and 15 s P95; first action at most 4 s and 20 s; release after cancel at most 5 s P95.

## Rollback

- Every change is its own commit, so each can be reverted alone.
- Settings default to today's provider and behavior. Removing the new settings restores Sprint 11 behavior.
- No service, unit, model, or system setting is changed, so there is nothing to restore outside this repository.
