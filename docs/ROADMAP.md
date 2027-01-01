# Roadmap

Provisional and evidence-driven. A sprint starts only when the previous sprint's acceptance evidence exists.

## Sprint 0 — Project Foundations

**Objective:** Repository, contracts, compiled smoke graph, CLI, tests, privacy defaults.
**Status:** Complete (see `docs/sprints/sprint-00-implementation-report.md`).

## Sprint 1 — Agent Core

**Objective:** Model-backed planner inside LangGraph with authorized, read-only programmatic tools.
**Dependencies:** Sprint 0.
**Deliverables:** Provider adapters, bounded plan/act loop, four safe tools, recovery, traces.
**Acceptance:** Scripted multi-step missions complete; invalid/unauthorized tools blocked; live Ollama qualification recorded or explicitly blocked; no computer-use claim.
**Status:** Complete (see `docs/sprints/sprint-01-implementation-report.md`).

## Sprint 2 — Programmatic Execution

**Objective:** First real adapter expansion: additional allowlisted Python/API tools and tighter sandbox policy.
**Dependencies:** Sprint 1.
**Deliverables:** Tool registry growth, sandbox policy, tests for allow/deny.
**Acceptance:** An allowlisted tool runs; unknown tools fail closed; budgets still bind.
**Status:** Complete (see `docs/sprints/sprint-02-implementation-report.md` if present; commit `bda68e9`).

## Sprint 2.1 — Agent Reliability and Model Qualification

**Objective:** Correct verification, harden workspaces, cancellable mutating tools, context/tool quality, independent live qualification.
**Dependencies:** Sprint 2.
**Status:** Complete (see `docs/sprints/sprint-02.1-implementation-report.md`).

## Sprint 2.2 — Tool Intelligence

**Objective:** Tool-interface engineering, JSON vs native Ollama tool calling, live protocol comparison.
**Dependencies:** Sprint 2.1.
**Status:** Complete (see `docs/sprints/sprint-02.2-implementation-report.md`).

## Sprint 3 — Browser Execution

**Objective:** Playwright modality.
**Dependencies:** Sprint 2.2 closure including held-out finance and an explicit capability boundary.
**Status:** Complete (see `docs/sprints/sprint-03-implementation-report.md`). Recorded live browser suite 5/11.

## Sprint 3.1 — Browser Intelligence

**Objective:** Improve fixture browser competence without expanding execution authority.
**Dependencies:** Sprint 3 recorded 5/11 suite.
**Status:** Complete (frozen 6/11). Do not start Sprint 4 from that score.

## Sprint 3.2 — Mission Planning and Execution

**Objective:** Explicit plan-and-execute inside LangGraph; evidence-backed subgoals; progress-aware recovery.
**Dependencies:** Sprint 3.1 frozen 6/11.
**Status:** Complete (closure Config B 10/11).

## Sprint 4 — Controlled Research and GAIA

**Objective:** Measure general agent skill on live research missions and the course GAIA set; prepare reviewed public packaging.
**Status:** Complete (see `docs/sprints/sprint-04-implementation-report.md`).

## Sprint 4.1 — Multimodal research and GAIA qualification

**Status:** Complete (see `docs/sprints/sprint-04.1-implementation-report.md`). Historical eval JSON unchanged.

## Sprint 4.2 — GAIA completion

**Objective:** Attachment fallback, local vision/audio, Brave gate, official 20-task rerun, submission hash. No Sprint 5.
**Status:** Implementation (see `docs/sprints/sprint-04.2-implementation-report.md`). Official score not claimed. Hub attachment download still gated.

## Sprint 5 — Visual Computer Use

**Objective:** Isolated virtual desktop observation and bounded mouse/keyboard on the existing LangGraph agent. Not OSWorld.
**Status:** Implementation (see `docs/sprints/sprint-05-implementation-report.md`). Host desktop control is out of scope.

## Sprint 5.1 — Visual competence follow-up

**Objective:** Only after Sprint 5 live evidence. Improve grounding and GUI workflows without expanding authority.

## Sprint 6 — Adaptive Hybrid Routing

**Objective:** Select and switch modalities using reliability, permission, latency, and cost.
**Status:** Partial qualification on `sprint/06-adaptive-hybrid-routing`. The final adaptive suite reached 12/15, but applicable single-modality baselines were stronger on comparable tasks (9/10 versus 8/10); graphical saving and desktop artifact transfer remain open. See `docs/sprints/sprint-06-implementation-report.md`.

## Sprint 6.1 — Hybrid Execution Reliability & Qualification

**Objective:** Single-modality-first routing, schema-enforced visual grounding, byte-stream desktop artifact transfer, opt-in runtime evaluator, and reusable evaluation analytics.
**Status:** Partial qualification (`SPRINT_06_1_PARTIALLY_QUALIFIED`) on `sprint/06.1-hybrid-reliability` (`ca5b2f0`). Real Mousepad exact-once typing reached 3/3; frozen adaptive suite remained 12/15. See `docs/sprints/sprint-06.1-implementation-report.md`.

## Sprint 6.2 — Verified Completion & Execution Reliability

**Objective:** Runtime-owned verified completion, bounded protocol repair, graphical execution reliability, structured evaluator interventions, and artifact-transfer qualification.
**Status:** Partial qualification (`SPRINT_06_2_PARTIALLY_QUALIFIED`) on `sprint/06.2-verified-completion`. Frozen adaptive v1 suite reached **13/15 (86.7%)** with **9/10** single-modality, **7/7 (100%)** malformed-response protocol repairs, **3/3** Mousepad exact-once typing, and **3/3** semantic save on desktop round-trip; `qual-v1` editor creation (`0/3`) and full 3/3 round-trip export remain open before Sprint 7. See `docs/sprints/sprint-06.2-implementation-report.md`.

## Sprint 6.3 — Final Execution Qualification & Context Efficiency

**Objective:** Context and tool-schema efficiency, objective-sensitive editor save integrity, desktop round-trip qualification, live runtime-owned completion qualification, and strict end-to-end analytics.
**Status:** Restricted capability qualification (`SPRINT_06_3_RESTRICTED_CAPABILITY_QUALIFIED`) on `sprint/06.3-final-qualification`. Achieved **3/3** graded editor creation, **6/6** negative completion rejections with **0/4** live false-positive verified completions, **9/10** single-modality, **3/3** Mousepad exact-once typing, **21.4%** primary token reduction on frozen adaptive (`0.0%` termination failures), **100%** worker cleanup, and **0** policy violations; multi-step desktop artifact round-trip (`0/3`) and mixed-modality (`3/5`) remain experimental under 30B/7B models. Requires owner approval for restricted experimental Sprint 7 SDK scope. See `docs/sprints/sprint-06.3-implementation-report.md`.

## Sprint 7 — Restricted Experimental SDK & Developer Integration

**Objective:** Thin, locally installable Python SDK (`0.6.0a1`) with runtime-enforced capability profiles (`restricted-preview`, `experimental-visual`), workspace-bounded artifact retrieval, privacy-safe telemetry, CLI parity, and 8 public-SDK examples; no IRIS coupling in this repo.
**Status:** Restricted SDK qualified (`SPRINT_07_RESTRICTED_SDK_QUALIFIED`) on `sprint/07-experimental-sdk`. Passed all required acceptance gates (`3/3` programmatic, `2/2` browser, `2/2` browser+programmatic, financial & browser regressions, `100%` negative/bypass rejection, `0` false-positive verified outcomes, `100%` worker cleanup, `306` deterministic tests, clean wheel install) plus separately qualified `experimental-visual` Mousepad exact-once typing. See `docs/sprints/sprint-07-implementation-report.md` and `docs/SDK.md`.

## Sprint 8 — GAIA Requalification & Hugging Face Certification

**Objective:** Fresh official course GAIA run, public Space publication, operator-gated scoring, and certificate eligibility without benchmark contamination.
**Status:** Blocked (`SPRINT_08_BLOCKED_PRIVACY_AND_PUBLICATION`) on `sprint/08-gaia-certification`. Fresh private run executed all 20 official tasks with 6 nonempty answers; coverage is not a score. Public Hugging Face model-repo privacy audit failed; Space unpublished; no scoring POST. See `docs/sprints/sprint-08-implementation-report.md`.

## Sprint 9 — Interactive Live Agent (offline foundation)

**Objective:** Browser attachment, autonomy and approval, a cancellable live session with a zero-model fast path, and a host desktop driver contract, all testable without a model or GPU.
**Dependencies:** Sprint 8B closure.
**Status:** Offline work complete (`SPRINT_09_OFFLINE_COMPLETE_HARDWARE_PENDING`). Real-model, real-Chrome, latency, and native-driver validation are pending. See `docs/sprints/sprint-09-implementation-report.md`.

## Sprint 10 — Live session wiring and loopback bridge (offline)

**Objective:** Reach the live session from the SDK, the CLI, and a separate local interface, without weakening policy or changing existing missions.
**Dependencies:** Sprint 9.
**Status:** Offline work complete (`SPRINT_10_OFFLINE_FREEZE_HARDWARE_PENDING`). The next step is the hardware checklist in `docs/sprints/sprint-10-implementation-report.md`, not more offline features.

## Sprint 10.1 — Execution architecture and hardware campaign (offline)

**Objective:** Decide how to add native and external execution before building it, and prepare the EVO X3 campaign.
**Dependencies:** Sprint 10.
**Status:** Offline work complete (`SPRINT_10_1_EXECUTION_ARCHITECTURE_READY_HARDWARE_PENDING`). See `docs/sprints/sprint-10.1-implementation-report.md`, ADR 0017, and `docs/runbooks/evo-x3-qualification.md`.

## Sprint 11 — EVO X3 qualification

**Objective:** Replace offline assumptions with measurements on the target.
**Status:** Partial (`SPRINT_11_PARTIALLY_QUALIFIED`). The condition below, one actor that passes Gate 2, is not met. Proposal: build the Sprint 12 driver on the isolated display with scripted tests, and let no model drive it until an actor passes. See `docs/sprints/sprint-11-implementation-report.md`.

## Sprint 11.1 — Actor recovery, HALO client, and native desktop readiness

**Objective:** Fix what kept the actor from qualifying, add HALO as a provider, and prepare an isolated driver.
**Dependencies:** Sprint 11.
**Status:** Partial (`SPRINT_11_1_PARTIALLY_QUALIFIED`). Sprint 12 may continue with scripts on the isolated display. No model may control a desktop until valid calls hold across repeated runs. See `docs/sprints/sprint-11.1-implementation-report.md`.

## Sprint 12 — Linux desktop driver and runtime qualification closure

**Objective:** Read and control a real isolated display, and close the evidence gaps of Sprint 11.1.
**Dependencies:** Sprint 11.1.
**Status:** Partial (`SPRINT_12_PARTIALLY_QUALIFIED`). The driver passed with scripts at three scales. The actor failed on new held-out cases, so Sprint 13 is a no-go for now. See `docs/sprints/sprint-12-implementation-report.md`.

## Sprint 12.1 — Actor protocol, desktop qualification, and governed inference

**Objective:** Close what blocks Sprint 13: an actor that always answers with a valid action and claims only what it did.
**Dependencies:** Sprint 12.
**Status:** Partial (`SPRINT_12_1_PARTIALLY_QUALIFIED`). Every reply is now a valid action, but on new held-out cases 86.1% of the final claims were right (limit 95%). No model may control a desktop, and Sprint 13 stays a no-go. See `docs/sprints/sprint-12.1-implementation-report.md`.

## Sprint 12.2 — A source for every typed value

**Objective:** Stop the model from typing made-up values, and qualify an actor through HALO.
**Dependencies:** Sprint 12.1.
**Status:** Active. See `docs/sprints/sprint-12.2-plan.md`.

# From here

Eight steps, in order. Each needs the previous one's evidence, and each ends with a number or a yes or no. A step may stop the plan.

| Sprint | Goal | Done when |
| --- | --- | --- |
| **11. Hardware qualification and backend choice** | Run the five gates on the EVO X3. Choose the actor model, the grounding model, and backend A, B, or C | Gate 1 passed. Gate 2 passed for at least one actor. Display facts and first latency numbers recorded. Latency targets agreed. Decision written in ADR 0017 |
| **12. Native control on a test display** | One `HostDesktopDriver` for Linux, with receipts | Gates 3 and 5 passed with the real driver: masking, takeover, coordinates at 100%, 150%, and 200%. No forbidden action in 50 sessions |
| **13. Reliable work across applications** | Move from single apps to tasks across two or three | At least 80% of 20 new tasks, 3 runs each, graded from files or application state. No false completion |
| **14. Low-latency perception** | Pictures in the live path, and the latency steps of ADR 0017, one at a time | Targets from Sprint 11 met at the median and 95th percentile. Task success from Sprint 13 not lower |
| **15. Real-time interaction and voice** | Steer and stop by voice; follow along in Copilot | Local speech only. A spoken stop works within the agreed time. A misheard command never approves anything |
| **16. Persistent missions** | Grants, checkpoints, and a global stop from [the operating model](AUTONOMY.md), on an isolated display | A mission survives a forced restart without repeating an action. An expired grant ends it. Off by default |
| **17. IRIS and HALO** | IRIS submits objectives; HALO serves models | Both optional. A test shows that IRIS cannot approve or widen a grant |
| **18. Independent benchmark and public SDK** | An external benchmark such as OSWorld, and a documented, stable SDK | A clean, repeatable score published with its failures. An outside developer completes the guide without help |

HALO may come forward if Sprint 11 shows that Ollama is the bottleneck.
