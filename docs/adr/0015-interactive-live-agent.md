# ADR 0015 — Interactive live agent: attachment, autonomy, live session, host desktop

- **Status:** Accepted (Sprint 9). Offline tests only; not validated on real hardware.
- **Amends:** 0011-B (browser execution), for the "never attach a user profile" rule.
- **Related:** 0009-A (state persistence), 0011-D (isolated desktop, unchanged).
- **Amended by:** 0016, which exposes the live session through the SDK, the CLI, and a loopback bridge.

## Context

The agent graph runs a mission from start to finish with nobody present. An interactive agent works next to an operator who can approve, steer, pause, or take back the mouse, possibly in their own browser and on their own desktop.

## Decision

1. **Browser attachment is explicit.** `isolated` stays the default. `persistent_profile` needs a dedicated directory and refuses known personal profile locations. `cdp_attach` connects to loopback unless `allow_remote_cdp` is set, uses only the tab it opens, and leaves the browser running. Every mode keeps the fixture-origin boundary, so attaching does not open the internet.
2. **One authorization decision.** `execution/autonomy.py` classifies each action by risk and decides by mode: `dry_run`, `guide`, `ask_risky`, `drive`. An action the classifier does not understand counts as irreversible. An approval is bound to the exact action and target, is used once, and expires. Page and model text can never grant one. Since Sprint 12.2, desktop text that is neither in the objective nor on a page the model saw also needs approval, and is refused in `drive` whatever the policy allows.
3. **The live session is a LangGraph graph.** `core/live_session.py` holds at approvals, pauses, and takeovers with `interrupt`, and resumes from the last completed step. It is a separate graph because `core/agent.py` has no operator; it is not a second orchestrator.
4. **Session state is in memory.** 0009-A named human approval as a reason to reconsider durable checkpoints. They remain deferred: replaying an approval after a crash, against a screen that has changed, would be unsafe.
5. **Host desktop is a contract plus a guard.** Drivers only talk to the operating system. `HostActuator` applies exclusions, risk, redaction, and takeover around any driver. `allow_host_desktop` is false by default. No native driver exists, and the stub says so.

## Consequences

- The SDK, CLI, and agent graph behave as before. None of them exposes the live session, attachment, or the host desktop, and SDK profiles force host desktop and credential access off.
- Risk labels are heuristics on role and label text. A misleading label can be classified too low, so `drive` is for tasks where that is acceptable.
- Cancellation is cooperative: a model or tool call already running finishes first.
- Live results are always `unverified`. The live session does not judge its own answers.

## Alternatives

- Add operator holds to `core/agent.py`: rejected; it would refactor the qualified graph.
- Let each driver enforce exclusions: rejected; every new adapter could get it wrong.
- Use the default Chrome profile: rejected; it exposes every signed-in account.

## Reconsider if

A native driver passes the hardware checklist in the Sprint 9 report, or sessions must survive a process restart.
