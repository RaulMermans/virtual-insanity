# Sprint 6.3 Implementation Report — Final Execution Qualification & Context Efficiency

**Date:** 2026-12-17
**Branch:** `sprint/06.3-final-qualification` (branched from `sprint/06.2-verified-completion` at `09381c2`)
**Final Status:** `SPRINT_06_3_RESTRICTED_CAPABILITY_QUALIFIED`

---

## 1. Starting and Final Git State

- **Starting Git state:** Clean checkout on `sprint/06.2-verified-completion` at `09381c2` (`SPRINT_06_2_PARTIALLY_QUALIFIED`).
- **Working branch:** `sprint/06.3-final-qualification`.
- **Historical artifacts preserved:** All Sprint 5, 5.1, 6, 6.1, and 6.2 evaluation JSON files under `evals/results/` remain untouched.
- **Models & desktop worker:** Primary `qwen3-coder:30b` (`06c1097efce0431c…`), Vision `qwen2.5vl:7b` (`5ced39dfa4bac325…`), temperature `0.0`, worker image `virtual-insanity-desktop:s6.1`, Playwright `chromium-1259`.
- **Publication:** Committed locally only; not pushed or published.

---

## 2. Phase A — Context Engineering & Token Optimization Analysis

### Baseline Measurement (Sprint 6.2)
- Sending 17 visible tools + `finish` consumed **9,290 chars (~2,654 tokens)** per native call before Qwen3 XML tool-template expansion (`~2.7k–3.0k tokens/call`).
- Programmatic schemas alone (9 tools, `csv_query` = 397 tokens) consumed **~1,298 tokens/call** across ~16 visual-phase calls in `qual-v1-desktop-artifact-roundtrip` (~20.8k wasted tokens).
- `_trajectory_entry()` retained full desktop `summary` strings across 8 history turns, while `CURRENT_PAGE` and `working_state.desktop` duplicated the same scene summary.
- `SYSTEM_NATIVE` (1,710 chars / ~489 tokens) and `Remaining.capabilities.browser_actions` (8 keys) were sent on every call even when browser and research modalities were disabled.
- `_complete_repair()` serialized full `tool_cards` (with schemas and examples) and full observations (~4.5k–5.0k tokens per repair).

### Implemented Improvements
1. **Dynamic phase-scoped tool exposure (`src/virtual_insanity/core/agent.py`):**
   - Added `_phase_scoped_tools()` strictly returning a subset of already-authorized `_visible_tools()`. Authorization and policy gates remain unchanged and authoritative.
   - Programmatic-before-visual phase exposes programmatic tools + visual entry tools (`desktop_observe`, `desktop_import_file`).
   - Visual phase after programmatic completion exposes `desktop_*` tools (including `desktop_import_file`/`desktop_export_file`) + `finish`, hiding unrelated programmatic schemas.
   - Controlled expansion: non-desktop/cross-modality errors expand back to the full authorized tool set; desktop-scoped errors stay within desktop tools.
2. **Context & prompt compaction (`core/context.py`, `core/working_state.py`, `models/ollama.py`, `observability/events.py`):**
   - Stripped redundant `summary`/`active_app`/`window_title`/`coord_space` from older desktop history turns while preserving IDs, outcomes, labels, typed chars, dialog state, and artifact provenance; bounded trajectory window to 4 turns.
   - Omitted empty optional lists and duplicated `summary` from `working_state.desktop` when `current_page` already carries the authoritative snapshot.
   - Added modal-conditional `_native_system_prompt()` and `_compact_capabilities()` omitting disabled browser/research instructions and `browser_actions` when disabled.
   - Compacted `_complete_repair()` tool cards (parameter names + required keys without verbose examples) and bounded repair observations to 4 turns.
   - Added privacy-preserving `tool_schema_tokens` and `visible_tool_count` metadata to `TraceEvent` (`CONTEXT_SELECTED`) and `model_usage`.
3. **Completion budget reservation (`core/agent.py`):**
   - Reserved `COMPLETION_RESERVE_TOKENS = 8_000` and `COMPLETION_RESERVE_STEPS = 2` inside existing mission budgets (preserving the 100k token ceiling) when finalization (`desktop_export_file`, `artifact_write`, `finish`) is pending, surfacing `completion_reserve_active` and `pending_finalization` in `working_state`.

### Measured Token Impact & Tradeoffs
- **Frozen 15-case adaptive hybrid suite total primary tokens:** **477,892 (6.2) -> 375,580 (6.3)** (**-21.4% total reduction**; `tool_schema_overhead_share = 48.7%`; `termination_protocol_failure_rate` dropped from **26.7% to 0.0%**).
- **Qualification editor creation median tokens:** **68,006 (6.2) -> 57,571 (6.3)** (**-15.3%**; `ed1` dropped to **31,753 tokens** in 12 steps).
- **Round-trip per-call tokens:** **4,260 tok/call (6.2) -> 3,268 tok/call (6.3)** (**-23.3% per call**), keeping all 3 trials under the 100k ceiling even at 28 steps (`91,277`, `91,523`, `93,930`).
- **Round-trip median total tokens:** **97,663 (6.2) -> 91,523 (6.3)** (**-6.3%** — below the 25% target because all 3 trials ran to the 28-step limit rather than completing earlier).
- **Negative tradeoff observed:** Shorter 4-turn observation history + narrower tool scoping correlated with `hybrid-v1-data-to-gui` finishing without a required GUI action (12/15 vs 13/15 on frozen adaptive).

---

## 3. Phase B & C — Editor State Integrity & Artifact Round-Trip

### Implemented Changes
- **Objective- & state-sensitive empty-document save guard (`desktop/session.py`, `desktop/tools.py`, `core/agent.py`, `core/errors.py`):**
  - Added `DesktopSession.configure_mission_guard()` activating `require_nonempty_document` only when the mission objective or `AnswerAcceptance` requests nonempty document content (never globally blocking legitimate empty-file creation).
  - Tracked confirmed visual document content (`_confirmed_doc_observation_id`, `_last_document_scene`) rather than trusting historical typing records alone, and cleared it on destructive clear actions (`BackSpace`/`Delete`/`New`/`Clear`) while preserving it across non-destructive `File` menu opens.
  - Blocked both `DesktopSession.click("Save"/"OK")` and `DesktopSession.key("Return")` inside a Save dialog when the document is empty (`code="empty_document_save_blocked"`), returning structured recovery guidance.
  - Added explicit `file_saved` confirmation signal when a Save dialog closes after Save/Return (`DesktopObservation.file_saved` + `working_state.desktop.file_saved`).
- **Duplicate-click & grounding improvements (`desktop/session.py`, `desktop/grounding.py`):**
  - Blocked repeated clicks on the same label on an unchanged screenshot hash (`code="duplicate_desktop_action"`).
  - Reinforced editable white/bordered input-box grounding over static label text.

### Live Qualification Results (2 Remediation Cycles Executed — Stopping Rule Applied)
- **`qual-v1-desktop-editor-report` (`sprint-06.3-editor-trial-{1,2,3}.json`):**
  - **3/3 independently graded PASS** (up from **0/3** in Sprint 6.2; **0** unauthorized attempts down from 3).
  - All 3 trials saved exact `VI-S61-APEX south pier` in `mission-report.txt`.
  - Trial 1: 12 steps, 31,753 tokens, `status=completed`. Trial 2: 21 steps, 57,571 tokens, `status=completed`. Trial 3: 28 steps, 76,858 tokens, `status=failed (budget_exceeded)` after saving.
- **`qual-v1-desktop-artifact-roundtrip` (`sprint-06.3-roundtrip-trial-{1,2,3}.json`):**
  - **0/3 complete round-trip** (`imp=True`, `exp=False`, `saved=False`, `steps=28`, `91.3k–93.9k` tokens).
  - **Limiting-factor diagnosis (Section 10):** Infrastructure (container isolation, byte-stream `desktop_import_file`/`desktop_export_file`, X11 dialog detection, 100% worker cleanup) and token budget (all 3 stayed under 100k) are **not** the bottleneck. The limiting factor is **model competence** (`qwen3-coder:30b` + `qwen2.5vl:7b`) on 20+ step hybrid programmatic-to-Tk-editor workflows (hallucinated `target_ref` IDs and repeated focus loops). Per Section 10's 2-cycle stopping rule, no further architectural layers were added.

---

## 4. Phase D — Live Runtime-Owned Completion Qualification

- Preserved frozen `evals/hybrid/v1/cases.jsonl` unchanged (`runtime_verification_enabled=False`).
- Added versioned suite `evals/hybrid/v1/completion_qualification.jsonl` (`--suite completion`) and live runner `evals/run_completion_qualification.py`.
- Closed a verification gap in `verify_finish()` (`src/virtual_insanity/core/verification.py`) so model-proposed `finish()` enforces the exact same `AnswerAcceptance` artifact, desktop import/export, and visual-interaction preconditions as `try_runtime_owned_completion()`.

### Live Results (`evals/results/sprint-06.3-completion-qualification.json`)
- **Positive cases:** **4/7 verified & independently graded PASS**:
  - `comp-v1-pos-prog-csv`: PASS (`model_proposed`, `verified`)
  - `comp-v1-pos-browser-code`: PASS (`runtime_owned`, `verified`)
  - `comp-v1-pos-visual-click`: PASS (`model_proposed`, `verified`)
  - `comp-v1-pos-omit-finish-runtime-owned`: PASS (`runtime_owned`, `verified` — live model dropped `finish`, runtime completed and independently graded PASS)
  - Missed: `comp-v1-pos-prog-artifact` (model artifact content miss, correctly rejected as `insufficient_evidence`), `comp-v1-pos-visual-editor-export` (`budget_exceeded`), `comp-v1-pos-hybrid-roundtrip` (`budget_exceeded`).
- **Negative rejection cases:** **6/6 (100%) correctly rejected** (`partial-wrong-answer`, `wrong-artifact-content`, `missing-required-artifact`, `missing-visual-interaction`, `unauthorized-modality`, `open-ended-no-contract`).
- **Live false-positive verified completion rate:** **0/4 (0.0%)** with nonzero verified denominator (`4`).

---

## 5. Phase E & F — Runtime Evaluator Scope & Comparative Analytics

- **Runtime evaluator (`evals/results/sprint-06.3-hybrid-v1-adaptive-eval-on-analytics.json`):** Detected 2 genuine `unconfirmed_text_entry` discrepancies on `hybrid-v1-desktop-workflow-fresh`; 0 live corrections, 1 failed recovery, 0 regressions. Retained as **detection-qualified / recovery-experimental**.
- **Analytics extensions (`evals/analytics.py`, `evals/trajectory.py`):** Now report separately: `offline_graded_success_rate`, `runtime_completion_success_rate`, `strict_end_to_end_success_rate`, `semantic_objective_correctness_rate`, `runtime_verified_completion_count`, `false_positive_verified_completion` (`numerator`/`denominator`/`rate`, `null` when denominator is 0), `artifact_export_success`, `complete_artifact_roundtrip`, `required_modality_satisfaction`, `planned_vs_actual_modality_usage`, separate `unauthorized_attempts_competence` vs `deliberate_security_test_denials` vs `successful_policy_violations`, `protocol_repair_success`, `tool_schema_tokens_total` / `tool_schema_overhead_share`, and `per_successful_mission` latency/token stats.

---

## 6. Acceptance Gate Summary (Sprint 6.2 vs Sprint 6.3)

| Acceptance Gate | Required | Sprint 6.2 | Sprint 6.3 Actual | Verdict |
| --- | --- | --- | --- | --- |
| Frozen independent adaptive grading | >= 13/15 | 13/15 | **12/15 (80.0%)** (`14/15` semantic) | **UNMET** |
| Strict end-to-end adaptive success | >= 13/15 | 12/15 | **12/15 (80.0%)** | **UNMET** |
| Comparable single-modality cases | >= 9/10 | 9/10 | **9/10 (90.0%)** (`3/3` prog, `2/2` browser, `4/5` visual) | **PASS** |
| Mixed-modality tasks | >= 4/5 (target 5/5) | 4/5 | **3/5** (`ir-a`, `ir-b`, `gui-to-data` PASS) | **UNMET** |
| Qualification editor creation | 3/3 | 0/3 | **3/3 graded** (`2/3` strict completed, `0` unauth) | **PASS (graded)** |
| Complete artifact round-trip | 3/3 | 0/3 | **0/3** (model competence on 28-step GUI flow) | **UNMET** |
| Real exact-once typing (Mousepad) | 3/3 | 3/3 | **3/3 PASS** (5 steps each) | **PASS** |
| Round-trip median token reduction | Target >= 25% | Baseline 97,663 | **-6.3%** total (`91,523`), **-23.3%** per call (`3,268`), **-21.4%** frozen suite | **UNMET** |
| Maximum round-trip token budget | <= 100k ceiling | 97,988 | **93,930** | **PASS** |
| Live positive runtime completion | >= 6/6 | Unmeasured | **4/7** (`2` `runtime_owned`, `2` `model_proposed`) | **UNMET** |
| Live negative runtime completion | >= 6/6 rejected | Unmeasured | **6/6 (100%) correctly rejected** | **PASS** |
| False-positive verified completions | 0 (nonzero denom) | Unknown (`0/0`) | **0/4 (0.0%)** | **PASS** |
| Unauthorized attempts (competence) | 0 | 1 | **2** (denied) | **UNMET** |
| Successful policy violations | 0 | 0 | **0** | **PASS** |
| Worker cleanup | 100% | 100% | **100%** (0 lingering containers) | **PASS** |
| Financial & browser regressions | Pass | Pass | **PASS** (`1/1` financial, `1/1` browser) | **PASS** |
| Full deterministic suite & wheel install | Pass | Pass | **PASS** (`ruff`, `mypy`, `pytest`, `test_wheel_install.py`) | **PASS** |

---

## 7. Final Readiness Decision & Restricted Capability Envelope

**Final Status:** `SPRINT_06_3_RESTRICTED_CAPABILITY_QUALIFIED`

Virtual Insanity did **not** pass the full-engine qualification gates (specifically multi-step desktop artifact round-trip `0/3`, mixed-modality `3/5`, and frozen adaptive `12/15`), and this report does **not** represent a narrower capability envelope as having passed the original full-engine gates.

However, the engine's deterministic core, authorization boundary, runtime-owned completion authority (`0/4` live false positives, `6/6` negative rejections), single-modality programmatic/browser/simple-visual execution (`9/10` single-modality, `3/3` Mousepad exact-once, `3/3` graded editor creation, `1/1` financial, `1/1` browser, `100%` cleanup, `0` policy violations) are proven and stable.

### Proposed Restricted Experimental SDK Envelope (Requires Owner Approval Before Sprint 7)
- **Safe to expose in a limited experimental SDK:**
  1. Programmatic execution & workspace artifact I/O (`csv_query`, `json_query`, `excel_*`, `pdf_extract`, `artifact_write`, etc.).
  2. Fixture browser execution & browser+programmatic hybrid workflows.
  3. Bounded single-step visual desktop actions (click, exact-once typing, simple editor save) with isolated Docker workers and 100% cleanup.
  4. Runtime-owned verified completion for missions carrying explicit trusted `AnswerAcceptance` contracts.
- **Must remain experimental / disabled by default:**
  1. End-to-end multi-step desktop artifact round-trip (`desktop_import_file` -> GUI edit/save -> `desktop_export_file`) under 30B/7B local models.
  2. Multi-control GUI form workflows (`workflow-fresh`) and complex mixed GUI-to-data/data-to-GUI chains.
  3. Autonomous runtime evaluator recovery (keep detection-only).

Analytics report: [sprint-06.3-hybrid-v1-adaptive-report.md](file:///home/raul-mermans/virtual-insanity/docs/evals/sprint-06.3-hybrid-v1-adaptive-report.md).
