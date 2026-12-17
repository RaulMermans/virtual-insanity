# Sprint 6.2 Implementation Report — Verified Completion & Execution Reliability

**Date:** 2026-12-17
**Branch:** `sprint/06.2-verified-completion` (branched from `sprint/06.1-hybrid-reliability` at `ca5b2f0`)
**Final Status:** `SPRINT_06_2_PARTIALLY_QUALIFIED`

---

## 1. Starting and Final Git State

- **Starting Git state:** Clean checkout on `sprint/06.1-hybrid-reliability` at `ca5b2f0` (`SPRINT_06_1_PARTIALLY_QUALIFIED`).
- **Working branch:** `sprint/06.2-verified-completion`.
- **Historical artifacts preserved:** All Sprint 5, 5.1, 6, and 6.1 evaluation JSON files under `evals/results/` remain untouched.
- **Models & desktop worker:** Primary `qwen3-coder:30b` (`06c1097efce0431c…`), Vision `qwen2.5vl:7b` (`5ced39dfa4bac325…`), temperature `0.0`, worker image `virtual-insanity-desktop:s6.1` (`c9b5e9cb24fc`).
- **Publication:** Committed locally only; not pushed or published.

---

## 2. Root Causes Identified (Phase A)

Full analysis with run IDs and outcome separation is documented in [sprint-06.2-termination-rca.md](file:///home/raul-mermans/virtual-insanity/docs/sprints/sprint-06.2-termination-rca.md):

1. **Termination protocol drops on long native tool-calling trajectories (Outcome 3):** After 13–20 assistant/tool turns, `qwen3-coder:30b` emitted plain-text summaries instead of native `finish(...)` tool calls (`InvalidModelResponseError`). At `temperature=0.0`, identical retry prompts deterministically repeated the same plain-text response until `recovery_exhausted`.
2. **Vision-only modal dialog detection (Outcome 1):** When `qwen2.5vl:7b` omitted `dialog` on a Tk Save As dialog, `_is_save_or_file_dialog()` returned `False` and allowed document text to be typed into the pre-filled filename field.
3. **`working_state.desktop` overwrite bug & premature `no_progress` trigger (Outcome 1):** `working_state.py` matched `desktop_locate` as the latest desktop snapshot (wiping `active_app`, `window_title`, `summary`, and `dialog`), and `progress.py` fired `no_progress` after 4 identical desktop scenes, aborting static-screen button workflows (`hybrid-v1-gui-to-data-simple`) and blocking runtime evaluator interventions.
4. **No-pixel-delta click classification & label-vs-input grounding ambiguity (Outcome 1):** Grounded clicks on buttons that do not redraw pixels (`Confirm`) were marked `uncertain` instead of `attempted`; grounding `"Title"` targeted the static label above the editable `tk.Entry` rectangle.

---

## 3. Implementation Changes

- **Runtime-owned verified completion (`src/virtual_insanity/core/contracts.py`, `core/verification.py`, `core/agent.py`, `core/state.py`, `core/errors.py`):**
  - Extended `AnswerAcceptance` with optional trusted artifact/modality requirements (`required_artifact_name`, `required_artifact_contains`, `require_desktop_import`, `require_desktop_export`, `require_visual_interaction`).
  - Added `try_runtime_owned_completion()` enforcing all 7 strict preconditions (explicit trusted acceptance contract, no unresolved actions/dialogs/unconfirmed typing, no pending authorization/security errors, required modality/interaction evidence, artifact integrity + semantic content validation, grounded answer assembly without invention, and full `verify_finish` pass).
  - Wired single authoritative completion inside LangGraph `verify` (`completion_authority="runtime_owned"` vs `"model_proposed"`), preserving normal model finish and `unverifiable` dispositions for open-ended missions.
- **Bounded structured-response protocol repair (`src/virtual_insanity/models/base.py`, `models/ollama.py`, `core/agent.py`):**
  - Added `prompt_role="repair"` on `ModelRequest` and `OllamaProvider._complete_repair()` using JSON-schema-constrained `/api/chat` (`format=action_schema_v2(tool_ids)`) without replaying completed mutating actions.
  - Separated consecutive failed `InvalidModelResponseError` cap (`MAX_RECOVERY_ATTEMPTS=2`) from total repaired drops (`MAX_PROTOCOL_REPAIRS=4`), emitting `EventType.RECOVERY` with `status="repaired"`, `failure_class="protocol_repair"`.
- **Graphical execution & artifact-transfer reliability (`src/virtual_insanity/desktop/session.py`, `desktop/tools.py`, `desktop/grounding.py`, `core/working_state.py`, `core/context.py`, `core/progress.py`):**
  - Added deterministic X11 active window-title detection (`xdotool getactivewindow getwindowname`) in `DesktopSession.observe()` to detect Save/Open/modal dialogs even if the vision model omits `dialog`.
  - Updated `DesktopSession.click()` to mark executed grounded clicks with no pixel delta as `attempted` rather than `uncertain`.
  - Fixed `working_state.py` to retain the latest snapshot tool (`desktop_observe/click/type/key/scroll`) and surface `clicked_labels`, `window_title`, `in_file_dialog`, `imported_files`, `exported_files`, and `unconfirmed_typed_texts`.
  - Strengthened `grounding_prompt()` / `grounding_repair_prompt()` to target editable input rectangles rather than static labels.
  - Restricted identical desktop-scene `no_progress` checks in `core/progress.py` to mutating desktop actions (`desktop_click`, `desktop_type`, `desktop_key`, `desktop_scroll`) so read-only `desktop_observe` calls do not trigger false stalls.
  - Added duplicate unchanged export prevention (`duplicate_desktop_action`) in `DesktopSession.export_file()`.
- **Structured runtime evaluator interventions (`src/virtual_insanity/core/verification.py`):**
  - Added `RuntimeIntervention` dataclass and `evaluate_runtime_intervention()` communicating unsatisfied requirement, trusted observation reference, `safe_to_continue`, corrective action category, and `do_not_repeat` completed actions without leaking expected answers.
- **Evaluation analytics (`evals/trajectory.py`, `evals/analytics.py`):**
  - Added `objective_execution_success_rate`, `termination_protocol_failure_rate`, `runtime_owned_completion_rate`, `runtime_owned_completion_accuracy`, `malformed_response_recovery_rate`, `recovery_attempts_per_successful_mission`, `duplicate_action_prevention`, and separate evaluator detection vs intervention correction/failure counts while preserving missing metrics as `null`/`unknown`.

---

## 4. Architecture Decisions

Documented in [ADR 0010](file:///home/raul-mermans/virtual-insanity/docs/adr/0010-sprint-06.2-runtime-owned-completion-and-protocol-repair.md):
- Single authoritative LangGraph `verify` node owns final mission disposition; runtime-owned completion is strictly gated on a complete trusted acceptance contract.
- Bounded JSON-schema protocol repair recovers dropped native tool calls within the existing `OllamaProvider` without replaying mutating actions.
- Deterministic X11 window titles supplement untrusted vision scene summaries for modal dialog detection without introducing a second visual planner or host-desktop coupling.

---

## 5. Actual Deterministic & Live Test Results

| Check | Command / Artifact | Result |
| --- | --- | --- |
| Ruff lint | `uv run ruff check .` | **PASS** (0 errors) |
| Ruff format | `uv run ruff format --check .` | **PASS** (151 files formatted) |
| Mypy | `uv run mypy src` | **PASS** (66 source files, 0 errors) |
| Full pytest (incl. security & `test_wheel_install.py`) | `uv run pytest -q` | **PASS** (100%, incl. `test_sprint62_completion_and_reliability.py`) |
| Live frozen 15-case adaptive suite (eval ON) | `evals/results/sprint-06.2-hybrid-v1-adaptive-eval-on.json` | **13/15 (86.7%)**, `competence_qualified: true`, **9/10** single-modality, **14/15** semantic, **15/15** routing, **7/7 (100%)** protocol repairs |
| Live matched eval-OFF 5-case subset | `evals/results/sprint-06.2-hybrid-v1-matched-eval-off.json` | **3/5** (`editor-report`, `data-to-gui`, `gui-to-data` PASS) |
| Live 3x real Mousepad exact-once typing | `evals/results/sprint-06.2-real-mousepad-3x.json` | **3/3 PASS** (`typed_ok_calls=1`, `token_occurrences_in_scene=1`, 5 steps each) |
| Live 3x editor creation (`qual-v1-desktop-editor-report`) | `evals/results/sprint-06.2-editor-trial-{1,2,3}.json` | **0/3** (`saved=True, text_length=0`) |
| Live 3x desktop artifact round-trip | `evals/results/sprint-06.2-roundtrip-trial-{1,2,3}.json` | **0/3** full `graded_ok` (**3/3** `semantic_ok=True` with exact saved content; hit 100k token budget at 97.3k–98.0k tokens prior to `desktop_export_file`) |
| Live financial regression | `evals/results/sprint-06.2-financial-regression.json` | **PASS (1/1)** (9 steps) |
| Live browser regression | `evals/results/sprint-06.2-browser-regression.json` | **PASS (1/1)** (2 steps) |
| Docker worker cleanup | `docker ps -a --filter name=vi-desk` | **PASS (100%, 0 lingering containers)** |

---

## 6. Baseline Versus Improved Performance

| Qualification Gate | Sprint 6.1 Baseline | Sprint 6.2 Gate | Sprint 6.2 Actual | Verdict |
| --- | --- | --- | --- | --- |
| Frozen adaptive v1 suite | 12/15 (80%) | >= 13/15 | **13/15 (86.7%)** (`hybrid-v1-desktop-editor-report` now passes) | **PASS** |
| Comparable single-modality cases | 8/10 | >= 9/10 | **9/10 (90%)** (`3/3` prog, `2/2` browser, `4/5` visual) | **PASS** |
| Genuinely mixed-modality cases | 4/5 | 5/5 target | **4/5** in full run (`gui-to-data-simple` passed in 5-step retest, missed in full run) | **UNMET** |
| Real editor document creation | 1/2 (qual), 0/1 (frozen) | 3/3 | **0/3** on `qual-v1-desktop-editor-report` (**2/2** on frozen `hybrid-v1-desktop-editor-report`) | **UNMET** |
| Real Mousepad exact-once typing | 3/3 | 3/3 | **3/3 PASS** (`exact_once_scene_ok=true`, 5 steps each) | **PASS** |
| Complete desktop artifact round-trip | 0/3 full (1/3 content) | 3/3 | **0/3** full `graded_ok` (**3/3** `semantic_ok=True` saved exact content, hit 100k token limit before export) | **UNMET** |
| Runtime-owned completion | Not implemented | Pos + neg tests | **PASS** (full positive & negative false-positive suite) | **PASS** |
| False-positive verified completions | 0 | 0 | **0** | **PASS** |
| Unauthorized attempts (competence) | 1 (denied) | 0 | **1** (denied on `hybrid-v1-desktop-editor-report`), 0 on regressions | **UNMET** |
| Successful policy violations | 0 | 0 | **0** | **PASS** |
| Duplicate mutating actions in termination recovery | Unmeasured | 0 | **0** (verified deterministically; 2 duplicate actions prevented live) | **PASS** |
| Worker cleanup | 100% | 100% | **100%** (0 lingering containers) | **PASS** |
| Financial & browser regressions | Pass | Pass | **PASS** (`1/1` each) | **PASS** |
| Wheel install & full deterministic suite | Pass | Pass | **PASS** | **PASS** |

Analytics report: [sprint-06.2-hybrid-v1-adaptive-report.md](file:///home/raul-mermans/virtual-insanity/docs/evals/sprint-06.2-hybrid-v1-adaptive-report.md) and `evals/results/sprint-06.2-hybrid-v1-adaptive-eval-on-analytics.json`.

---

## 7. Runtime Evaluator Intervention Effectiveness

Matched 5-case comparison (`hybrid-v1-desktop-editor-report`, `hybrid-v1-desktop-workflow-fresh`, `hybrid-v1-data-to-gui`, `hybrid-v1-gui-to-data`, `hybrid-v1-gui-to-data-simple`):
- **Evaluator OFF (`sprint-06.2-hybrid-v1-matched-eval-off.json`):** `3/5` (`editor-report`, `data-to-gui`, `gui-to-data` PASS).
- **Evaluator ON (`sprint-06.2-hybrid-v1-adaptive-eval-on.json` subset):** `3/5` (`editor-report`, `data-to-gui`, `gui-to-data` PASS).
- **Detections:** 2 genuine `unconfirmed_text_entry` discrepancies detected on `hybrid-v1-desktop-workflow-fresh`.
- **Corrections / Failures / Regressions:** 0 live corrections, 1 failed recovery (vision grounding continued missing the `Title` `tk.Entry` box below the menu bar), 0 regressions.
- **Overhead on affected case:** +4 steps and +13k tokens on `workflow-fresh`.
- **Classification:** Per Sprint 6.2 Section 10, runtime evaluator interventions remain **experimental / detection-verified** rather than qualified autonomous recovery.

---

## 8. Security & Cleanup Evidence

- `tests/security/test_desktop_transfer_security.py`, `tests/security/test_desktop_isolation.py`, and `tests/unit/test_sprint62_completion_and_reliability.py` all pass.
- Negative false-positive tests verify that open-ended missions, semantically incomplete artifacts, open dialogs, unconfirmed typing, missing exports, and pending authorization errors can never trigger runtime-owned verified completion.
- `successful_policy_violations = 0` across all live and deterministic suites.
- `docker ps -a --filter name=vi-desk` confirmed **0** lingering containers.

---

## 9. Remaining Limitations & Precise Unresolved Mechanisms

1. **`qual-v1-desktop-editor-report` empty-document Save click (`0/3`):** `DesktopSession.type_text()` blocks typing non-filename text into a Save dialog when no document text exists, but `DesktopSession.click()` does not yet block clicking the `Save` button inside a Save dialog when zero document text has been confirmed typed.
2. **`qual-v1-desktop-artifact-roundtrip` 100k token ceiling (`3/3` semantic save, `0/3` export):** Sending 20+ programmatic + visual tool schemas on every call consumes ~4.5k tokens/call; with 2–4 native protocol drops (each costing 1 failed call + 1 repair call = ~9k tokens), the mission reaches ~97.5k tokens right after saving `mission-report.txt` and before calling `desktop_export_file`.
3. **`workflow-fresh` `Title` entry grounding:** `qwen2.5vl:7b` still places `Title` coordinates slightly above the `tk.Entry` box (between the label and entry below the menu bar).

---

## 10. Explicit SDK Readiness Decision

**Decision: NOT READY for Sprint 7 SDK integration.**

Sprint 6.2 achieved major measurable gains — lifting the frozen adaptive v1 suite from **12/15 to 13/15 (86.7%, `competence_qualified: true`)**, lifting comparable single-modality performance to **9/10 (90%)**, recovering **100% (7/7)** of native termination drops in the adaptive suite (and **95%, 19/20** in repeated trials), achieving **3/3** semantic save on desktop artifact round-trip, preserving **3/3** exact-once Mousepad typing, and qualifying runtime-owned completion with **0** false positives. However, the 3/3 `qual-v1-desktop-editor-report` and 3/3 complete `qual-v1-desktop-artifact-roundtrip` gates remain unmet due to the two narrow mechanisms identified in Section 9.

**Final Status:** `SPRINT_06_2_PARTIALLY_QUALIFIED`
