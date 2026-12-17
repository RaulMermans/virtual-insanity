# Sprint 6.3 Plan — Final Execution Qualification & Context Efficiency

**Date:** 2026-12-17
**Branch:** `sprint/06.3-final-qualification` (branched from `sprint/06.2-verified-completion` at `09381c2`)
**Baseline Qualification:** `SPRINT_06_2_PARTIALLY_QUALIFIED`

---

## 1. Baseline Evidence Preserved

All historical evaluation results under `evals/results/` remain untouched. The Sprint 6.2 baseline distinguishes:

- Frozen adaptive v1 independent offline grading: **13/15** (`86.7%`).
- Frozen adaptive v1 offline grading combined with successful runtime termination: **12/15** (strict end-to-end).
- Qualification editor creation (`qual-v1-desktop-editor-report`): **0/3** (`saved=True, text_length=0`).
- Complete desktop artifact round-trip (`qual-v1-desktop-artifact-roundtrip`): **0/3** full export (**3/3** semantic save inside worker before hitting the 100k token budget at 97.3k–98.0k tokens).
- Real Mousepad exact-once typing: **3/3**.
- Native protocol repair in frozen adaptive suite: **7/7 (100%)**.
- Runtime evaluator: detection-verified, no demonstrated live success uplift (`3/5` ON vs `3/5` OFF).
- Live verified completions in frozen suite: **0** (runtime verification off by design); live false-positive verification rate: **unknown** (`null`, denominator 0).

---

## 2. Phase A — Context Engineering & Token Optimization

### Root-Cause Measurements (Sprint 6.2 Round-Trip)
- 17 visible tools + `finish` consume **9,290 chars (~2,654 tokens)** per primary model call before Qwen3 XML tool-template expansion (~2.7k–3.0k tokens/call).
- Programmatic schemas alone (9 tools) consume **~1,298 tokens/call** (`csv_query` alone is ~397 tokens) and were re-sent on all ~16 visual-phase calls (~20.8k wasted tokens).
- Desktop interaction schemas (6 non-entry tools) were sent during the initial programmatic phase (~3.4k wasted tokens).
- `_trajectory_entry()` retained desktop scene `summary` strings across the last 8 observations while `CURRENT_PAGE` and `working_state.desktop` duplicated the same scene summary.
- `_complete_repair()` serialized full `tool_cards` (with schemas + examples) and full observations, costing ~4.5k–5.0k tokens per repair.

### Minimal Evidence-Backed Changes
1. **Dynamic phase-scoped tool exposure (`core/agent.py`):**
   - Separate visibility from authorization: `_phase_scoped_tools()` only filters a subset of the already-authorized `_visible_tools()`. Policy and modality gates remain authoritative.
   - Programmatic-before-visual phase: expose programmatic tools + visual entry tools (`desktop_observe`, and `desktop_import_file` when transfer is enabled).
   - Visual phase after programmatic work has already succeeded: expose `desktop_*` tools (including `desktop_import_file`/`desktop_export_file`) + `finish`, hiding unrelated programmatic data-inspection schemas.
   - Controlled expansion: whenever `last_error_class` is set or recovery is active, expose the full authorized tool set.
2. **Context compaction (`core/context.py`, `core/working_state.py`, `models/ollama.py`):**
   - Strip redundant `summary` text from older desktop observations in `_trajectory_entry()` while preserving IDs, outcomes, labels, typed chars, dialog state, and artifact provenance.
   - Omit empty optional lists and duplicated `summary` from `working_state` when `current_page` carries the authoritative snapshot.
   - Compact `_complete_repair()` tool cards (compact parameter keys without verbose examples) and bound repair observations to the latest 4 items.
   - Record `tool_schema_chars` and estimated `tool_schema_tokens` in `model_usage` and trace events for analytics.
3. **Completion budget reservation (`core/agent.py`):**
   - Inside existing `max_tokens` (100k) and `max_steps` (28), reserve `COMPLETION_RESERVE_TOKENS = 8_000` and `COMPLETION_RESERVE_STEPS = 2` when required finalization (`desktop_export_file`, `artifact_write`, `finish`) is pending.
   - When the reserve activates, surface `completion_reserve_active` and `pending_finalization` in `working_state` and narrow exposed tools to finalization tools + recovery escape hatch.
   - Target: **>= 25% reduction** in median round-trip primary-model tokens (from 97,663 to <= 73,247 tokens) within the existing 100k ceiling.

---

## 3. Phase B — Editor State & Save Integrity

1. **Objective- & state-sensitive empty-document save guard (`desktop/session.py`, `core/agent.py`):**
   - Pass explicit mission context (`require_nonempty_document`) derived from the mission objective / acceptance contract to `DesktopSession`, without globally prohibiting legitimate empty-file creation.
   - Track observed document content state (not historical typing records alone): check both confirmed document text visibility in the observed editor scene and whether any document text was actually confirmed present before Save As was opened.
   - In both `DesktopSession.click()` (clicking `Save`/`OK` inside a Save/File dialog) and `DesktopSession.key()` (pressing `Return`/`Enter` inside a Save/File dialog), when `require_nonempty_document` is True and observed document content is empty:
     - Prevent the invalid save (`action_outcome="not_attempted"`).
     - Raise a structured, actionable `ToolError(..., code="empty_document_save_blocked")` instructing the model to press `Escape` or click `Cancel`, click the document canvas, type the required content, verify it appears, and then save.
2. **Visual grounding & duplicate-click guards (`desktop/grounding.py`, `desktop/session.py`):**
   - Prevent repeated `Confirm` / identical-label clicks on an unchanged screen (`duplicate_desktop_action`) when the label was already clicked with `action_outcome="attempted"` on the exact same screenshot hash.
   - Strengthen editable-field grounding guidance so static labels (`Title`) are not clicked instead of the bordered white input rectangle directly below/beside them.

---

## 4. Phase C — Complete Artifact Round-Trip Qualification

- Qualify all 8 mandatory steps on `qual-v1-desktop-artifact-roundtrip` (3/3 trials): compute source data -> write `summary.txt` -> `desktop_import_file` -> GUI edit -> Save As `mission-report.txt` -> `desktop_export_file` -> independent semantic + provenance check -> `SUCCEEDED` + 100% worker cleanup.
- Preserve all path protections, extension/size limits, container isolation, and dual authorization.

---

## 5. Phase D — Live Runtime-Owned Completion Qualification

- Preserve frozen `evals/hybrid/v1/cases.jsonl` unchanged (runs with `runtime_verification_enabled=False`).
- Add a separate versioned live completion qualification suite `evals/hybrid/v1/completion_qualification.jsonl` (`--suite completion`) that attaches legitimate `AnswerAcceptance` contracts (never leaking hidden benchmark answers into agent prompts) and runs with runtime verification enabled:
  - **6+ positive cases:** verified programmatic results, verified graphical artifact, verified hybrid artifact round-trip, and runtime-owned completion when the model omits `finish`.
  - **6+ negative cases:** rejection of partial completion, wrong artifact content, unresolved visual action outcomes (open dialog / unconfirmed typing), pending authorization failure, and open-ended mission without acceptance contract.
- Independently grade every runtime-verified completion and verify `false_positive_verified_completions == 0` with nonzero verified denominator.

---

## 6. Phase E — Runtime Evaluator Scope

- Retain the runtime evaluator as **detection-qualified / recovery-experimental**.
- Do not build a new critic or autonomous recovery agent.
- Measure intervention detection, correction, failure, regression, and cost impact in analytics.

---

## 7. Phase F — Evaluation Analytics Correctness

- Extend `evals/analytics.py` and `evals/trajectory.py` to report separately:
  - Offline graded success, semantic objective correctness, runtime completion success, and **strict end-to-end success** (requiring `graded_ok` AND `status == "succeeded"` AND mandatory evidence/artifact checks).
  - Runtime-verified completion count and false-positive verified completion rate with explicit numerator & denominator (`null` when denominator is 0).
  - Successful artifact export rate and complete artifact round-trip rate.
  - Required modality satisfaction and planned-vs-actual modality usage.
  - Separate counts for unauthorized attempts during competence missions, deliberate security-test denials, and successful policy violations.
  - Protocol repair success, primary & vision token consumption, tool-schema token overhead, and latency/tokens per successful mission.

---

## 8. Verification & Acceptance Gates

- Deterministic checks: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src`, `uv run pytest -q` (including security & `test_wheel_install.py`).
- Live qualification with `qwen3-coder:30b` and `qwen2.5vl:7b` (`temperature=0.0`, 100k token ceiling):
  - Frozen adaptive v1: >= 13/15 graded, >= 13/15 strict end-to-end, >= 9/10 single-modality, >= 4/5 (target 5/5) mixed-modality.
  - Editor creation (`qual-v1-desktop-editor-report`): 3/3.
  - Complete artifact round-trip (`qual-v1-desktop-artifact-roundtrip`): 3/3 with >= 25% median token reduction.
  - Real Mousepad exact-once typing: 3/3.
  - Live completion qualification: >= 6/6 positive verified, >= 6/6 negative rejected, 0 false positives with nonzero denominator.
  - Financial & browser regressions: pass. Worker cleanup: 100%.
