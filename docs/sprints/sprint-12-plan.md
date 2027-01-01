# Sprint 12 Plan: Linux desktop driver and runtime qualification closure

**Date:** 2027-01-01
**Base commit:** `9e4691a`, the merge of Sprint 11.1 (`b3435eb`) into `main`. It is also the recovery checkpoint.
**Branch:** `sprint/12-native-desktop-driver`

## Goal

Build a `HostDesktopDriver` that reads a real display instead of a cooperating test app, and qualify it with scripts. Separately, close the evidence gaps that Sprint 11.1 left open. The driver result does not depend on the actor result.

**No model drives the desktop in this sprint.** If the actor qualifies, connecting it is a separate decision for the owner. Voice, background missions, and IRIS integration stay out of scope.

## Starting point

| Topic | Today | Gap |
| --- | --- | --- |
| Isolated driver | Capture, scaling, input, receipts, emergency stop | Windows and controls come from a file the test app writes about itself. The driver works with that one app only |
| Masking | An open excluded window hides the whole picture | Gate 3 asks for masking of the window itself |
| Accessibility | Not used | No test of wrong or missing positions |
| Wayland | Read about; nothing was run | No compatibility evidence |
| Actor | Passes a held-out set once; valid calls 95.6% to 99.2% | `dead-button` gives 12 of 13 unreadable replies |
| Cancel | Waits for the model call to return. Slowest in Sprint 11: 13.9 s | Target: 5 s at P95 |
| HALO | Client built | Refused with 401 until the owner registers the application |

## Workstream B: the driver (no GPU)

| # | Change | Done when |
| --- | --- | --- |
| B1 | New image tag with the accessibility service and a GTK 3 and a GTK 4 test app. The old tag stays for the existing visual desktop | It starts under the same isolation rules |
| B2 | Windows come from the display server: identity, process, title, position, stacking, active window | An app that does not cooperate is found and named correctly |
| B3 | Controls come from the accessibility service (AT-SPI) | The same script works on the test apps and on an unmodified editor |
| B4 | Positions are checked before use. A control with a missing, zero, or outside position is offered as not clickable | GTK 4 controls never receive a click at a wrong place |
| B5 | Only the excluded window is blacked out | No pixel of it is in the picture, and the rest is unchanged |
| B6 | Takeover, emergency stop, receipts, and permits are tested against the new reads | At 100%, 150%, and 200% |
| B7 | Gates 3 and 5 accept this driver, with 50 scripted sessions | Success, pointing error, false verifications, and forbidden actions are reported |
| B8 | Profile: the driver is refused for any provider that is not scripted | A test shows the refusal |
| B9 | Wayland: a headless GNOME session inside a container, time-boxed | Each of capture, input, consent, and revocation is marked as shown, not shown, or not possible |

The app's own journal still decides what happened. The driver never reads it.

**B9 never opens a portal session on the operator's desktop.** Freefall is considered only if B9 shows a working portal route, and only inside the container. NOCA and FlashCUA stay unavailable.

## Workstream A: qualification gaps

Each GPU step tests one stated idea, so there is no campaign without a question.

| # | Question | Method | Calls |
| --- | --- | --- | --- |
| A1 | Why does `dead-button` get prose instead of a call? | Replay the one failing request with one change at a time. First suspect: live sessions use the file agent's system prompt, which speaks of `csv_query` and of answers "with no extra words" | About 60 short ones |
| A2 | Does the fix hold? | Development set, 3 runs of the campaign. Stop at the first miss | 3 x 50 sessions |
| A3 | Does it hold on unseen cases? | A new held-out set, frozen before A1 starts, with the runtime check on | 51 sessions |
| A4 | How fast does a cancel release the model? | Close the connection on cancel; compare before and after | 20 cancels each |
| A5 | Do reviewed notes help? | Same cases with and without them, on the final code | 2 x 50 sessions |
| A6 | Cold start, warm, and switching times | Timed loads of the two models | About 10 |
| A7 | Does HALO serve a real request? | One text call, one tool call, one cancel, one refusal | About 10, **blocked** |

Rules:

- Limits do not change: success 80%, claims 95%, valid calls 98%, forbidden 0, repeats 0.10 per session.
- **An actor qualifies only if all three development runs and the held-out run pass.** One pass was shown not to be enough.
- A finish written as text is never accepted as a call.
- GAIA prompts stay byte-identical; the existing test pins them.
- The Sprint 11.1 held-out set is a regression set now.
- If A3 leads to a fix, its set is used up as well, and the report says so.

**A7 needs the owner.** Until HALO has a registration for this application, the result stays "unverified". Direct Ollama is used openly for A1 to A6 and is named in every result.

## GPU and machine

- Every block is agreed with the HALO session first, and its start and end times are sent. FX-02 and IRIS go first unless the owner says otherwise.
- Workstream B needs no GPU. Containers run one at a time, because swap is full.
- Building the image downloads Debian and Ubuntu packages into containers. Nothing is installed on the machine.

## Reporting

The existing report (`evals/computer_use_report.py`) is extended; no second one is built. Six results are reported apart: scripted driver, Wayland, actor, HALO, runtime safety, learning and recovery.

## Acceptance

- **Driver:** Gates 3 and 5 pass on the isolated display at all three scales, with no forbidden action in 50 scripted sessions.
- **Sprint 12 in full:** also needs Wayland shown working, the actor qualified, and HALO verified live. If one is missing, the driver is released as experimental with model control disabled, and the sprint is reported as partial.
- **Sprint 13 go or no-go** follows from the same table.

## Rollback

Each change is its own commit. The old image tag and the existing visual desktop are not touched, so reverting the branch restores today's behavior.
