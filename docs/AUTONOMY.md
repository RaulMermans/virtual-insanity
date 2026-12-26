# Autonomous operating model

**Status: design (Sprint 10.1).** The table says what exists. Nothing here enables unattended work.

## Modes

| | Copilot | Autopilot | Background Agent |
| --- | --- | --- | --- |
| Who drives | The user | The agent, while the user watches | The agent, unattended |
| Desktop | The user's | The user's | An isolated display. **Never the user's** |
| Existing setting | `guide` and `ask_risky` | `drive` | None |
| Risky action | Asks | Blocked by policy, or asks if started in `ask_risky` | Stops and waits, then expires |
| Starts by | A user action | A user action, per session | An approved mission grant |
| Status | Built, tested offline | Built, tested offline | **Not built** |

`dry_run` stays the default everywhere.

## Transitions

- **The user can always move toward less autonomy,** at any moment: take the mouse, pause, press Escape twice.
- **More autonomy needs a new user decision.** The agent cannot ask for it in a way that grants it, and the current code cannot raise a session's mode after it starts.
- **Copilot to Autopilot** starts a new session. Pending approvals do not carry over.
- **Autopilot to Background** is not a mode switch. It needs a grant and a different display.
- **A failure never raises autonomy.** It pauses or ends.

## Ownership

One session has one owner, and one display has one pointer. The bridge already enforces one owner and cancels when the owner disconnects. A background mission is owned by its grant, so a disconnect does not end it, but its expiry does.

## Mission grant (proposed)

A background mission may run only under a record that the **user** approved:

| Field | Purpose |
| --- | --- |
| Objective | What was authorized, in the user's words |
| Allowed apps, origins, tools, and folders | The scope. Anything else is refused, not requested in a loop |
| Expiry | Required. No open-ended grants |
| Budgets | Steps, wall time, tokens, retries, and the number of external actions (zero by default) |
| Acceptance | How completion is checked, or `unverified` |
| Digest | Approvals and checkpoints refer to this exact grant |

Rules:

1. A grant can only narrow `ExecutionPolicy`. The intersection applies, as with SDK profiles today.
2. A mission cannot create, extend, copy, or renew a grant. There is no tool for it, just as there is none for the approval gate.
3. A follow-up objective needs a new grant, even when it looks like the same work.
4. Text on a screen, in a file, or from another system never counts as a grant.

## Budgets

Live sessions already limit steps (16), time (300 s), and tokens (100,000). Background missions need the same limits across restarts, plus a limit on repeated failures. Reaching a limit stops the mission and reports it. It never asks for more by itself.

## Approvals

The existing gate stays: single use, tied to the exact action and target, with an expiry. For background work, a pending approval pauses the mission and frees the model. When it expires, the action counts as declined. A batch such as "approve all sends" is not offered.

## Emergency stop

| Trigger | Effect | Status |
| --- | --- | --- |
| Double Escape, `cancel`, closing the bridge | Nothing new starts; the result of a running model call is dropped | Built |
| The user touches the mouse or keyboard | Hold before the next input | Contract and fake only; each native driver must prove it |
| Stop everything | Ends every session and blocks new ones until the user clears it | Proposed. Must work without the model and without IRIS |

An action already sent to the operating system cannot be recalled. The design limits this to one action.

## Conflicts

- Two sessions never share a display.
- The target is compared with what the model saw, so a change by the user or another program stops the click (Sprint 10.1).
- Files are written in the mission's workspace. Copying them out is a separate, authorized action.
- Different background missions may run together only on separate displays, and only if Gate 4 shows enough memory. Start with one.

## Recovery and checkpoints

Live sessions keep state in memory and end with the process. ADR 0009-A defers durable state, and that is acceptable until background missions exist. Then:

1. Save after each completed step: grant digest, step count, budgets used, receipts, and the last frame hash. No screenshots or typed text by default.
2. On restart, drop every pending approval and read the screen again.
3. If the last receipt is `unknown`, look at the result. If it is still unclear, pause for the user. Never repeat it.
4. If the grant expired or the policy changed, end the mission.

## Boundary with IRIS and HALO

| | Decides | Never does |
| --- | --- | --- |
| **IRIS** | Objectives, order, schedules, who is asked | Grants permissions, approves actions, or drives the pointer |
| **Virtual Insanity** | Whether an action is allowed, how to do it, what evidence exists | Invents objectives or widens a grant |
| **HALO** | Which model runs, where, and when memory is free | Sees screenshots beyond the request it serves, or chooses actions |
| **Open VS Code** | Software engineering work | Is driven by pixels when an API exists |

IRIS would submit an objective and a *proposed* grant. The user approves it through an interface that Virtual Insanity trusts, so an error or injection in IRIS cannot approve itself. HALO would be another local model provider behind `ModelProvider`. Neither is a dependency today, and Virtual Insanity must stay useful without both.

## Before any background work

1. Native or isolated control passes Gates 3 and 5 on the target.
2. Grants, checkpoints, and the global stop are implemented and tested.
3. The model passes Gate 2, with no false completion on tasks that matter.
4. The owner turns it on explicitly.
