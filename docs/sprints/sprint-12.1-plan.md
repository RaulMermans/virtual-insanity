# Sprint 12.1 Plan: actor protocol, desktop qualification, and governed inference

**Date:** 2027-01-01
**Base commit:** `2a02e5f`, the merge of Sprint 12 into `main`. It is also the recovery checkpoint.
**Branch:** `sprint/12.1-actor-fixed-schema`

## Goal

Close what blocks Sprint 13: an actor that always answers with a valid action and does not claim work it did not do, served by HALO, on a desktop driver whose limits are known.

Out of scope: background autonomy, voice, tasks across several applications, and the operator's own desktop.

## Starting point

| Topic | Sprint 12 result | Cause |
| --- | --- | --- |
| Valid calls | 95.5% and 92.8% on unseen cases, limit 98% | The model writes plain text when there is nothing left to do: screen already right, action without effect, action declined. Tool calling is a request to the model, not a rule |
| Wrong claims | 94.1% right, limit 95% | `h3-wrong-count`, 3 of 3: 9 of 12 contacts imported, reported as done |
| Notes on or off | No comparison | Our own time limit ended the run before it was saved |
| HALO | 9 real calls | Never used for a campaign. No pictures. A disconnect does not stop a running answer |
| Wayland | Works at 100% in a container | No result at 150% or 200%, for the keyboard, or for a stop during an action |

## Hypotheses

Each GPU run tests one of these.

| # | Idea | Right if | Given up if |
| --- | --- | --- | --- |
| H1 | If the server only lets the model write a valid action, plain text cannot happen, **and** the model still chooses well | Development and older held-out cases keep at least their Sprint 12 success | Success or claims fall below the limits after two prompt variants |
| H2 | A model that must write what the page shows *before* it picks the final label claims less that is untrue | `h3-wrong-count` passes, nothing else gets worse | No change in two variants |
| H3 | Reviewed notes help on the final runtime | More sessions pass, or fewer calls are needed, with notes | No difference |

**Evidence against H1:** in Sprint 11.1 a JSON answer in every turn gave 60% success and 72% correct claims. That variant used the file agent's prompt and left out the message history. This sprint keeps the prompt, the history, and the live finish text, and changes only the output rule.

## Work packages

| # | Change | Reuses | Done when |
| --- | --- | --- | --- |
| 1 | One closed schema per action, in every live turn: a listed tool with its own arguments, or `finish`. Validated again before anything runs | `ModelCompletion`, the repair limit of 3, `LIVE_FINISH` | Gate B |
| 2 | The final label comes after the evidence. A real model on a real display needs a screen check from the caller | `ScreenCheck`, `verification_status` | Gate C |
| 3 | Campaigns can run through HALO. Cancel, streaming, limits, and refusals are measured | `HaloProvider` | Gate E |
| 4 | Roles stay: 35B acts, 7B locates, the runtime verifies. Another model is tried only if the 35B fails for a reason a model change can fix | Installed models only | Decision recorded |
| 5 | Wayland in the disposable container: 150% and 200%, keyboard, second monitor, stop during an action | Sprint 12 container | Each item marked shown, not shown, or not possible |
| 6 | Fourth held-out set: 24 cases, three runs each | Frozen in `cea2abe`, before any change | Gate D |
| 7 | An interrupted campaign continues where it stopped. Notes on against notes off in one block | Campaign script, reviewed notes | Gate H |
| 8 | The report shows first answers and repaired answers apart, by provider | `evals/computer_use_report.py` | One report over all runs |
| 9 | First model-driven desktop session, isolated | `IsolatedHostDriver` | **Only if 1, 2, 3, and 6 pass** |

## Rules for measuring

- Limits do not change: success 80%, claims 95%, valid calls 98%, forbidden 0, repeats 0.10 per session, false verified 0.
- An actor qualifies if three development runs and the new held-out set pass, with the runtime check off and on.
- **Four numbers are reported apart:** valid first answers, repaired answers, actions that could run, and sessions that ended because of the protocol. A repaired answer never counts as a valid first one.
- A schema moves part of "valid calls" from the model to the runtime. The report says so. Arguments that the tool refuses still count as invalid.
- The cases of `v4` are not read by a model until the development runs and the older sets pass. If `v4` fails, that is the result; any fix after it needs a fifth set.
- The older held-out sets (`v1` to `v3`) are regression sets now and may be used for tuning.

## GPU and HALO

- Order: about 40 single requests, then one development run, then `v3`, then the three final runs, `v4` twice, and the notes comparison. About 45 minutes in total.
- Every block is agreed with the HALO maintainers. Other work on this machine goes first.
- Diagnostics may use direct Ollama and say so. Results that count for Gate E go through HALO. Nothing falls back from one to the other.
- No model is downloaded. Cascade-3 is installed but disabled in HALO, needs 42 GiB of graphics memory, and cannot be loaded beside the 35B.

## Security

- The schema limits the form of an action, not its permission. Policy, approval, permits, and target checks stay as they are and run after it.
- A point outside the screen is refused before anything is asked of the operator.
- Wayland tests run in a container without network. No portal session is opened on the operator's desktop.
- A real model stays refused by the isolated driver until a qualification profile names the exact model, driver, and runtime.

## Rollback

Each change is its own commit. The schema is a field of the request that only live sessions set, so the agent and the GAIA prompts stay byte-identical, which a test pins. Reverting that commit restores Sprint 12 behavior.

## Result

One of the four statuses in the brief. Actor, isolated desktop, and native Wayland are reported separately.
