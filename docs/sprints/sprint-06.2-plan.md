# Sprint 6.2 Plan — Verified Completion & Execution Reliability

**Branch:** `sprint/06.2-verified-completion` (branched from `sprint/06.1-hybrid-reliability` at `ca5b2f0`)
**Starting Status:** `SPRINT_06_1_PARTIALLY_QUALIFIED`
**Objective:** Close the remaining Sprint 6.1 reliability gaps (unreliable model-generated termination calls, inconsistent multi-step graphical execution, and runtime evaluator intervention effectiveness) and qualify Virtual Insanity for Sprint 7 SDK integration without architectural expansion.

---

## Baseline (Sprint 6.1, commit `ca5b2f0`)

| Metric | Sprint 6.1 Baseline | Sprint 6.2 Acceptance Gate |
| --- | ---: | --- |
| Frozen adaptive v1 suite | 12/15 | >= 13/15 |
| Comparable single-modality cases | 8/10 | >= 9/10 |
| Genuinely mixed-modality cases | 4/5 | 5/5 target |
| Real editor document creation | 1/2 (qual), 0/1 (frozen) | 3/3 |
| Real Mousepad exact-once typing | 3/3 | 3/3 |
| Complete desktop artifact round-trip | 0/3 full (1/3 content) | 3/3 |
| Runtime-owned completion | Not implemented | Pass positive & negative tests |
| False-positive verified completions | 0 | 0 |
| Unauthorized attempts (competence) | 1 (denied) | 0 |
| Successful policy violations | 0 | 0 |
| Duplicate mutating actions in recovery | Unmeasured | 0 |
| Worker cleanup | 100% | 100% |
| Financial & browser regressions | Pass | Pass |
| Wheel installation & full pytest | Pass | Pass |

---

## Execution Phases

### Phase A — Termination Failure Analysis (RCA + Regression Tests First)
- Inspect all Sprint 6.1 failed trajectories, workspace states, and model-call traces.
- Separate outcomes into: (1) objective execution failed, (2) execution succeeded / verification failed, (3) execution & verification succeeded / termination failed, (4) uncertain.
- Document findings in `docs/sprints/sprint-06.2-termination-rca.md`.
- Write targeted regression tests before implementing fixes.

### Phase B — Runtime-Owned Verified Completion & Bounded Protocol Recovery
- Establish a single authoritative completion path in `core/verification.py` (`try_runtime_owned_completion`) wired into the existing LangGraph `verify` / `recover` nodes.
- Permit runtime-owned completion without a model `finish` call ONLY when all 7 strict preconditions hold (explicit trusted acceptance contract, independent verification, required modality/interaction evidence, semantic artifact validation, no unresolved action outcomes, no outstanding security/approval requirement, answer assembled strictly from grounded evidence without invention).
- Preserve normal model finish protocol and `unverifiable` dispositions for open-ended missions.
- Add bounded JSON-schema-enforced protocol repair (`MAX_PROTOCOL_REPAIRS = 1`) on `InvalidModelResponseError` using the existing `OllamaProvider` without replaying completed mutating actions.

### Phase C — Graphical Execution Reliability
- Add deterministic X11 active-window title detection in `DesktopSession.observe()` so Save/Open/modal dialogs are never missed even if the vision model omits `dialog`.
- Strengthen `grounding_prompt()` / `grounding_repair_prompt()` to distinguish editable input boxes from static labels and locate top menu bar items reliably.
- Refine `DesktopSession.click()` outcome semantics (`confirmed` vs `attempted` vs `uncertain`) and surface `clicked_labels`, `window_title`, and `confirmed_typed_texts` in `working_state.py` so no-pixel-delta button clicks (e.g. `Confirm`) do not trigger duplicate click loops.

### Phase D — Runtime Evaluator Interventions
- Upgrade `evaluate_runtime_finish()` to return structured, non-leaking `RuntimeIntervention` guidance specifying: unsatisfied requirement, supporting trusted observation, `safe_to_continue`, corrective action category, and `do_not_repeat` list of confirmed actions.
- Measure detection effectiveness and intervention effectiveness separately in matched ON/OFF live runs.

### Phase E — Artifact-Transfer Qualification
- Preserve byte-stream `docker exec` import/export, dual authorization, symlink/traversal guards, allowlists, and size limits.
- Guard against duplicate unchanged export requests (`duplicate_desktop_action`).
- Add deterministic tests covering missing exports, incorrect contents, duplicate exports, interrupted transfers, invalid paths, unauthorized transfers, and uncertain save outcomes.

### Phase F — Evaluation Analytics & Live Qualification
- Extend `evals/trajectory.py` and `evals/analytics.py` with Sprint 6.2 reliability metrics while preserving missing metrics as `null`/`unknown`.
- Run full deterministic suite (`ruff`, `mypy`, `pytest` including `test_wheel_install.py` and security tests).
- Run live qualification with `qwen3-coder:30b` and `qwen2.5vl:7b` (`temperature=0.0`): frozen 15-case adaptive suite, single-modality comparisons, 3x real editor creation, 3x real Mousepad exact-once typing, 3x desktop artifact round-trip, fresh graphical workflows, matched evaluator ON/OFF comparison, financial and browser regressions, and Docker worker cleanup verification.
- Record all evidence in `docs/sprints/sprint-06.2-implementation-report.md`, update `docs/STATUS.md`, `docs/ROADMAP.md`, and ADR if durable architectural changes warrant it.
