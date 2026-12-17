# Sprint 6.1 Plan — Hybrid Execution Reliability & Qualification

**Branch:** `sprint/06.1-hybrid-reliability`
**Baseline commit:** `3ccf689` (`main`, merging PR #15 `sprint/06-adaptive-hybrid-routing` at `4a6657c`)
**Date:** 2026-12-17

## 1. Verified Baseline & Environment

- Git working tree is clean on `main` (`3ccf689`), matching `/tmp/vi-sprint06-publish` (only `__pycache__` differs).
- Historical Sprint 5, 5.1, and 6 result files under `evals/results/` are preserved unchanged.
- `uv sync --locked --group dev && uv run pytest -q` passed 100% including `tests/integration/test_wheel_install.py` (using default `~/.cache/uv` where `faster-whisper` is cached; Sprint 6's failure was caused by an isolated `/tmp/virtual-insanity-uv-cache` without DNS access).
- Local Ollama models verified: `qwen3-coder:30b` (`06c1097efce0`) and `qwen2.5vl:7b` (`5ced39dfa4ba`).
- Local Docker desktop image verified: `virtual-insanity-desktop:s5.1` (`88db477940fa`), zero lingering `vi-desk` containers.

## 2. Failure Reconstruction Summary

1. **`hybrid-v1-desktop-editor-report`** (`f91321be-0f33-4e3c-8c00-e187fa4da905`):
   - *First incorrect decision:* Opened `Save As` before focusing/typing in the document canvas, then typed report text into the Save dialog's filename input (`saved_path=/home/viworker/VI-S5-ORBIT north dock.txt`, `text_length=0`).
   - *Categories:* Perception/field classification, planning/state tracking, verification.
   - *Correction:* Distinguish modal file-save dialogs from document editor canvases in scene perception and desktop interaction state; guard against typing document content into a Save dialog when the document is still empty; track explicit mutating action outcomes.

2. **`hybrid-v1-desktop-workflow-fresh`** (`3dff25b5-3432-4d82-a58b-467ebeda68a3`):
   - *First incorrect decision:* After typing `Mesa-27` into `Title`, located and clicked `Publish` directly, skipping `File -> Mark Ready`.
   - *Categories:* Perception (menu bar visibility), multi-step state tracking, verification.
   - *Correction:* Instruct scene perception to list top-level menu bar items (`File`, `Options`, etc.) even when closed; maintain structured visual interaction progress in working state.

3. **`hybrid-v1-gui-to-data`** (`2199ac2c-86c9-4052-aaf6-481968517681`):
   - *First incorrect decision:* `desktop_locate("Options")` returned an 11-token payload omitting `coord_space` (or malformed JSON), which failed closed with `invalid_coordinates`. At `temperature=0`, four retries repeated the exact same failure until `recovery_exhausted`.
   - *Categories:* Grounding response format, deterministic retry recovery.
   - *Correction:* Enforce Ollama JSON schema `format` on `locate` and `scene` vision calls; add one bounded clarifying retry on schema/convention failure without relaxing grounding safety checks.

4. **Real Mousepad exact-once typing** (`da421901-4ed0-45a7-90ee-3ec3f3b47a04`):
   - *First incorrect decision:* `act-0003` (`desktop_type("VI-REAL-17")`) succeeded and `VI-REAL-17` was already visible in `obs-0005`/`obs-0006`, but `visible_text` truncation + generic desktop pending text + lack of per-action confirmation caused the model to repeat `locate -> click -> type("VI-REAL-17")` three times until token budget exhaustion.
   - *Categories:* Context preservation, visual state tracking, missing duplicate-action guard.
   - *Correction:* Track mutating desktop action outcomes (`not_attempted`, `attempted`, `confirmed`, `uncertain`); preserve non-menu document text in packed context; reject blind duplicate typing when text is already confirmed or prior typing outcome is uncertain.

## 3. Implementation Plan

1. **Single-modality-first routing (`core/routing.py`, `core/agent.py`, `observability/events.py`, `evals/trajectory.py`):**
   - Deterministic `recommend_initial_modality()` preferring programmatic > browser > visual when single-modality suffices.
   - Track attempted vs successful vs failed modality transitions accurately in state and trace events; bound failed transition attempts.
   - Record session startup duration/overhead and cleanup status in trace events.

2. **Visual interaction reliability (`desktop/grounding.py`, `desktop/session.py`, `desktop/tools.py`, `core/context.py`, `core/working_state.py`):**
   - Ollama JSON schema `format` for grounding & scene calls + bounded repair retry.
   - Explicit `DesktopActionOutcome` (`not_attempted`, `attempted`, `confirmed`, `uncertain`) on mutating actions.
   - Duplicate-typing guard, uncertain-action retry guard, and Save-dialog vs empty-document guard.
   - Menu-bar visibility in scene prompt and non-menu text preservation in packed context.

3. **Secure desktop artifact transfer (`desktop/transfer.py`, `desktop/session.py`, `desktop/tools.py`, `tools/registry.py`, `execution/policy.py`, `core/contracts.py`, `workers/desktop/apps/editor.py`):**
   - Explicit `desktop_transfer` opt-in + policy gate.
   - `desktop_import_file` and `desktop_export_file` over `docker exec` byte streams (no host mounts, no shell), enforcing allowlisted extensions (`.txt`, `.csv`, `.json`, `.md`), size limits, symlink/traversal rejection, SHA-256 provenance, and workspace artifact registration.
   - Update `workers/desktop/apps/editor.py` with `File -> Open` so an imported file can be opened/edited/saved/exported in the isolated desktop.

4. **Runtime evaluation & bounded recovery (`core/verification.py`, `core/agent.py`, `core/contracts.py`, `evals/run_benchmark.py`):**
   - Add toggleable runtime evaluator (`VI_RUNTIME_EVALUATOR=1` / `--runtime-evaluator`) inside existing LangGraph `observe`/`verify`/`recover` nodes without exposing hidden grader answers.
   - Check required interaction evidence, graphical state consistency, repeated/contradictory actions, and artifact structure/content; route recoverable discrepancies through bounded recovery.

5. **Evaluation analytics (`evals/analytics.py`, `evals/trajectory.py`, `evals/run_benchmark.py`):**
   - Reusable analytics JSON + readable Markdown report covering all 14 Sprint 6.1 metrics with unknown values preserved as `null` (never `0`).

6. **Testing & Live Qualification:**
   - Deterministic unit, integration, and security tests for every new boundary.
   - Live evaluations: frozen adaptive v1 suite, comparable single-modality baselines, matched runtime-evaluator ON vs OFF, 3x repeated editor creation, 3x repeated Mousepad exact-once, 3x repeated desktop artifact round-trip, financial & browser regressions.
