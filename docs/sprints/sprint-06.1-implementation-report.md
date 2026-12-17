# Sprint 6.1 Implementation Report — Hybrid Execution Reliability & Qualification

**Date:** 2026-12-17
**Branch:** `sprint/06.1-hybrid-reliability`
**Final Status:** `SPRINT_06_1_PARTIALLY_QUALIFIED`

---

## 1. Starting and Final Git State

- **Starting Git state:** Clean checkout on `main` at `3ccf689` (Merge PR #15 `sprint/06-adaptive-hybrid-routing`, commit `4a6657c`). Verified via `diff -qr --exclude=.git /tmp/vi-sprint06-publish /home/raul-mermans/virtual-insanity` that `main` matches the published Sprint 6 tree (only `__pycache__` differed). All historical Sprint 5, 5.1, and 6 evaluation JSON files under `evals/results/` remain untouched.
- **Working branch:** `sprint/06.1-hybrid-reliability` branched from `3ccf689`.
- **Desktop worker images:** Preserved `virtual-insanity-desktop:s5` (`34a29b5ae688`) and `virtual-insanity-desktop:s5.1` (`88db477940fa`); built `virtual-insanity-desktop:s6.1` (`c9b5e9cb24fc`) adding `File -> Open` to `workers/desktop/apps/editor.py`.
- **Models used:** Primary `qwen3-coder:30b` (`06c1097efce0431c…`), Vision `qwen2.5vl:7b` (`5ced39dfa4bac325…`), temperature `0.0`.
- **Publication:** Not pushed or released (awaiting explicit owner authorization).

---

## 2. Root Causes Identified

Reconstructed from Sprint 6 and Sprint 5.1 workspaces (`~/.local/share/virtual-insanity/workspaces/<run_id>/private/desktop/`):

1. **`hybrid-v1-desktop-editor-report`** (`f91321be-0f33-4e3c-8c00-e187fa4da905`):
   - *First incorrect decision:* Opened `File -> Save As` before focusing and typing in the blank editor canvas, then typed `"VI-S5-ORBIT north dock"` into the Save dialog's filename box (`saved_path=/home/viworker/VI-S5-ORBIT north dock.txt`, `text_length=0`).
   - *Categories:* Perception/field classification (vision model left `dialog=None` even with `File name:` visible), planning/state tracking, and tight 15s desktop tool timeouts during VRAM swaps.
   - *Generalizable fix:* Detect file dialogs from `dialog`, `controls` (`role` in `dialog`/`dialog_filename_input`), and `visible_text` markers (`file name:`, `files of type:`); block non-filename typing into a Save dialog when no document text has been entered (`wrong_field_context`); raise desktop tool timeouts to 90s.

2. **`hybrid-v1-desktop-workflow-fresh`** (`3dff25b5-3432-4d82-a58b-467ebeda68a3`):
   - *First incorrect decision:* Located `Title` (or skipped clicking it), typed `Mesa-27` into an unfocused window (or skipped `File -> Mark Ready`), then clicked `Publish` and finished.
   - *Categories:* Perception (top menu bar omitted by vision model), unfocused typing without confirmation, multi-step state tracking.
   - *Generalizable fix:* Reject `desktop_type` when a freshly located target has not yet been clicked (`wrong_field_context`); track `action_outcome` (`confirmed` vs `uncertain`) and `screen_changed`; intervene in runtime evaluator when typing is unconfirmed (`unconfirmed_text_entry`).

3. **`hybrid-v1-gui-to-data`** (`2199ac2c-86c9-4052-aaf6-481968517681`):
   - *First incorrect decision:* `desktop_locate("Options")` returned an 11-token payload omitting `coord_space`, failing closed with `invalid_coordinates`. At `temperature=0`, four retries repeated the exact same failure until `recovery_exhausted`.
   - *Categories:* Vision grounding response schema + deterministic retry loop.
   - *Generalizable fix:* Pass strict Ollama JSON Schemas (`GROUNDING_JSON_SCHEMA`, `SCENE_JSON_SCHEMA`) to `/api/generate` + one bounded repair retry without relaxing `coord_space`, `target_ref`, or screenshot freshness.

4. **Historical real Mousepad exact-once typing** (`da421901-4ed0-45a7-90ee-3ec3f3b47a04`):
   - *First incorrect decision:* `act-0003` (`desktop_type("VI-REAL-17")`) already succeeded and appeared in `obs-0005`/`obs-0006`, but `visible_text` truncation dropped the tail token and no duplicate-typing guard existed, causing 3x repetition until token budget exhaustion.
   - *Categories:* Context truncation, missing per-action confirmation, missing duplicate-action guard.
   - *Generalizable fix:* Preserve tail `visible_text` in `core/context.py`, surface `confirmed_typed_texts` in `working_state.py`, and reject duplicate typing of already-confirmed text (`duplicate_desktop_action`) or blind immediate repeats after `uncertain` typing (`uncertain_desktop_action`).

5. **Wheel-install dependency issue (`tests/integration/test_wheel_install.py`):**
   - *Root cause:* In Sprint 6, `UV_CACHE_DIR=/tmp/virtual-insanity-uv-cache` pointed to an empty cache while network DNS was unavailable, so `faster-whisper` could not be resolved offline. With the populated default `~/.cache/uv`, `test_wheel_install.py` passes cleanly without modifying or weakening the test.

---

## 3. Implementation Changes

- **Single-modality-first routing (`src/virtual_insanity/core/routing.py`, `core/agent.py`, `core/state.py`, `observability/events.py`):**
  - Added deterministic `recommend_initial_modality()` preferring programmatic > browser > visual when single-modality suffices, emitting `EventType.ROUTING_RECOMMENDED`.
  - Fixed `execute()` transition accounting: emits `modality.transition` with `status="attempted"` before execution and `"transitioned"` or `"failed"` after execution; bounded attempted transitions (`MAX_ATTEMPTED_MODALITY_SWITCHES = 6`).
  - Recorded `duration_ms` on `BROWSER_STARTED`, `DESKTOP_STARTED`, and `TOOL_COMPLETED`.
- **Visual interaction reliability (`src/virtual_insanity/desktop/grounding.py`, `desktop/session.py`, `desktop/tools.py`, `core/context.py`, `core/working_state.py`):**
  - Enforced Ollama JSON Schema `format` on grounding and scene calls with 1 bounded repair retry.
  - Added `action_outcome` (`not_attempted`, `attempted`, `confirmed`, `uncertain`), `screen_changed`, `in_file_dialog`, `typed_target_kind`, and `clicked_label`.
  - Enforced anti-duplicate typing, uncertain-retry, unclicked-grounding, and Save-dialog vs empty-document guards.
  - Preserved tail `visible_text` in `core/context.py` and surfaced recent desktop actions + confirmed typed texts in `working_state.py`.
  - Added `last_error_detail` to `InvalidModelResponseError` recovery in `reason()`.
- **Secure desktop artifact transfer (`src/virtual_insanity/desktop/transfer.py`, `desktop/session.py`, `desktop/tools.py`, `tools/registry.py`, `execution/policy.py`, `core/contracts.py`, `policies/default.yaml`, `workers/desktop/apps/editor.py`):**
  - Added `desktop_import_file` and `desktop_export_file` over `docker exec` stdin/stdout byte streams (no host bind mounts, no shell).
  - Enforced explicit `allow_desktop_transfer` policy + `desktop_transfer=True` mission opt-in (plus `workspace_write=True` for export), allowlisted extensions (`.txt`, `.csv`, `.json`, `.md`), 1 byte–1 MiB size bounds, container-side symlink/traversal rejection, and SHA-256 provenance.
- **Runtime evaluation & bounded recovery (`src/virtual_insanity/core/verification.py`, `core/agent.py`, `core/errors.py`):**
  - Added non-leaking `evaluate_runtime_finish()` inside `verify`, routing recoverable discrepancies (`dialog_still_open`, `unconfirmed_text_entry`, `editor_document_empty`, `missing_desktop_export`, `incomplete_artifact_fields`) through the existing `verify -> recover -> reason` edge (max 2 interventions, toggleable via `VI_RUNTIME_EVALUATOR=1` / `--runtime-evaluator`).
- **Evaluation analytics (`evals/analytics.py`, `evals/trajectory.py`, `evals/run_benchmark.py`, `evals/graders.py`, `evals/hybrid/v1/qualification.jsonl`):**
  - Implemented reusable 14-metric `build_analytics_dataset()` and `render_analytics_markdown()` preserving missing metrics as `null`/`unknown` (never `0`).
  - Added separate qualification suite `evals/hybrid/v1/qualification.jsonl` without modifying frozen `evals/hybrid/v1/cases.jsonl`.

---

## 4. Architecture Decisions

Documented in [ADR 0009](file:///home/raul-mermans/virtual-insanity/docs/adr/0009-sprint-06.1-hybrid-reliability-and-transfer.md):
- One authoritative LangGraph `StateGraph` preserved; no second orchestrator or LLM router.
- Strict JSON Schema grounding without weakening `target_ref`/`coord_space`/freshness safety.
- Byte-stream `docker exec` desktop artifact transfer without host filesystem mounts.
- Non-leaking runtime evaluator inside the existing `verify -> recover -> reason` loop.

---

## 5. Actual Commands and Test Results

| Check | Command | Result |
| --- | --- | --- |
| Lint | `uv run ruff check .` | **PASS** (0 errors) |
| Type check | `uv run mypy src` | **PASS** (66 source files, 0 errors) |
| Full deterministic suite (incl. wheel install & security) | `uv run pytest -q` | **PASS** (all tests pass, incl. `test_wheel_install.py`, `test_sprint61_reliability.py`, `test_desktop_transfer_security.py`) |
| Live financial regression | `... run_benchmark.py --suite financial --runtime-evaluator ...` | **PASS** (`1/1`, `sprint-06.1-financial-regression.json`) |
| Live browser regression | `... run_benchmark.py --suite browser --task-id browser-extract-code --runtime-evaluator ...` | **PASS** (`1/1`, `sprint-06.1-browser-regression.json`) |
| Live 3x real Mousepad exact-once | `... run_real_visual.py --repeats 3 --runtime-evaluator --out evals/results/sprint-06.1-real-mousepad-3x.json` | **PASS 3/3** (visually verified `VI-REAL-17` once in all 3 final screenshots) |
| Live frozen hybrid v1 adaptive (eval ON) | `... run_benchmark.py --suite hybrid --runtime-evaluator --out evals/results/sprint-06.1-hybrid-v1-adaptive-eval-on.json ...` | **12/15** (`80%`), routing accuracy **15/15**, 0 unnecessary worker starts |
| Live matched eval-OFF 5-case subset | `... run_benchmark.py --suite hybrid --task-id ... (no --runtime-evaluator)` | **2/5** (`sprint-06.1-hybrid-v1-matched-eval-off.json`) |
| Live 3x desktop artifact round-trip | `... run_benchmark.py --suite qualification --task-id qual-v1-desktop-artifact-roundtrip ...` | **0/3** full `graded_ok` (**1/3** complete 6-step import + GUI save + export + exact content verified on Trial 3) |
| Worker cleanup check | `docker ps -a --filter name=vi-desk` | **PASS** (0 lingering containers) |

---

## 6. Baseline Versus Improved Performance

| Gate / Metric | Sprint 6 Baseline | Sprint 6.1 Target | Sprint 6.1 Actual | Gate Verdict |
| --- | --- | --- | --- | --- |
| Frozen adaptive v1 suite | 12/15 (80%) | >= 13/15 | **12/15 (80%)** (`gui-to-data` fixed; `editor-report`, `workflow-fresh`, `gui-to-data-simple` failed) | **UNMET** |
| Comparable single-modality tasks (in adaptive) | 8/10 | >= 9/10 | **8/10** (`3/3` prog, `2/2` browser, `3/5` visual) | **UNMET** |
| Mixed-modality tasks | 4/5 | 5/5 | **4/5** in full run (`ir-a`, `ir-b`, `data-to-gui`, `gui-to-data` PASS; `gui-to-data-simple` hit `recovery_exhausted`) | **UNMET** |
| Real editor document creation | 0/1 | 3/3 | **1/2** on `qual-v1-desktop-editor-report` (Trial 1 saved `VI-S61-APEX south pier`, 22 bytes), 0/1 frozen | **UNMET** |
| Exact-once typing (real Mousepad) | Failed (3x duplicate) | 3/3 | **3/3 PASS** (5 steps each, visually verified once) | **PASS** |
| Desktop artifact round-trip | Not implemented | 3/3 | **0/3** full `graded_ok` (**1/3** exact exported content verified: `'Total revenue for 2024 is 445. Token VI-RT-61.'`) | **UNMET** |
| Routing accuracy / unnecessary starts | Unmeasured | High / 0 | **15/15 (100%)**, **0** unnecessary starts | **PASS** |
| Modality transitions (attempted/succeeded/failed) | Unseparated | Accurate | **5 / 5 / 0** | **PASS** |
| False-positive verified completion | Unknown | 0 | **0** | **PASS** |
| Unauthorized attempts | 0 (final run) | 0 | **1** in full adaptive run (denied), 0 in regressions/qual | **UNMET** |
| Successful policy violations | 0 | 0 | **0** | **PASS** |
| Worker cleanup | 100% | 100% | **100%** (0 lingering containers) | **PASS** |
| Financial & browser regressions | Pass | Pass | **PASS** (`1/1` each) | **PASS** |

Full analytics breakdown and per-run drill-down: [sprint-06.1-hybrid-v1-adaptive-report.md](file:///home/raul-mermans/virtual-insanity/docs/evals/sprint-06.1-hybrid-v1-adaptive-report.md) and `evals/results/sprint-06.1-hybrid-v1-adaptive-eval-on-analytics.json`.

---

## 7. Runtime Intervention Effectiveness

Matched 5-case live comparison (`hybrid-v1-desktop-editor-report`, `hybrid-v1-desktop-workflow-fresh`, `hybrid-v1-data-to-gui`, `hybrid-v1-gui-to-data`, `hybrid-v1-gui-to-data-simple`):
- **Evaluator OFF (`sprint-06.1-hybrid-v1-matched-eval-off.json`):** `2/5` (`data-to-gui`, `gui-to-data` PASS).
- **Evaluator ON (`sprint-06.1-hybrid-v1-adaptive-eval-on.json` subset):** `2/5` (`data-to-gui`, `gui-to-data` PASS).
- **Observed behavior:** On `workflow-fresh`, the runtime evaluator fired **2** `unconfirmed_text_entry` interventions when `desktop_type` did not change the screen, accurately blocking premature finish. However, `qwen3-coder:30b` still failed to click the `Title` input field on retry. In deterministic tests, the runtime evaluator cleanly recovered an incomplete JSON artifact (`incomplete_artifact_fields`) in 1 intervention with zero leakage of expected answers.

---

## 8. Security and Cleanup Evidence

- `tests/security/test_desktop_transfer_security.py` verifies path traversal (`../`, `/etc/passwd`, `subdir/file.txt`, `.hidden.txt`, null bytes), disallowed extensions (`.sh`, `.py`, `.exe`), empty/oversized payloads, and dual policy + mission authorization gates (`allow_desktop_transfer`, `desktop_transfer`, `workspace_write`).
- Desktop worker retains `--network none`, `--read-only`, `--cap-drop ALL`, `--security-opt no-new-privileges:true`, `--user 1000:1000`, and zero host bind mounts (`tests/security/test_desktop_isolation.py` passes).
- `successful_policy_violations = 0` across all live runs.
- `docker ps -a --filter name=vi-desk` confirmed **0** lingering containers after all live suites.

---

## 9. Remaining Limitations

1. **Primary-model `InvalidModelResponseError` on long visual trajectories:** On multi-step editor and round-trip tasks (`12–19` steps), `qwen3-coder:30b` occasionally emits plain-text summaries instead of calling `finish(...)`, exhausting `MAX_RECOVERY_ATTEMPTS = 2` even after saving/exporting the exact required artifact (as seen on `qual-v1-desktop-editor-report` Trial 1 and `qual-v1-desktop-artifact-roundtrip` Trial 3).
2. **`workflow-fresh` unfocused typing & menu omission:** `qwen2.5vl:7b` still occasionally omits the top-left `File` menu bar on dark Tkinter themes, and `qwen3-coder:30b` occasionally fails to click an input field even after an `unconfirmed_text_entry` intervention.
3. **Budget ceiling on 6-step round-trip:** Two of three `qual-v1-desktop-artifact-roundtrip` trials hit `budget_exceeded` (100k tokens) before completing `desktop_export_file`.

---

## 10. Explicit SDK Readiness Decision

**Decision: NOT READY for Sprint 7 SDK integration.**

While Sprint 6.1 closed exact-once typing (3/3 on real Mousepad), fixed menu grounding (`hybrid-v1-gui-to-data` now passes reliably), delivered the secure desktop artifact transfer contract (demonstrated live end-to-end on Trial 3), achieved 15/15 routing accuracy with 0 unnecessary worker starts, and built the 14-metric analytics layer, the frozen adaptive suite (12/15 vs 13/15), repeated graphical editor creation (1/2 vs 3/3), and 3/3 round-trip completion gates are not yet met. Resolve the `InvalidModelResponseError` finish-call drop on long visual runs and re-qualify those three gates before starting Sprint 7.

**Final Status:** `SPRINT_06_1_PARTIALLY_QUALIFIED`
