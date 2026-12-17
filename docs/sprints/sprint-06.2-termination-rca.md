# Sprint 6.2 — Termination & Graphical Failure Root-Cause Analysis (Phase A)

**Baseline inspected:** `sprint/06.1-hybrid-reliability` (`ca5b2f0`)
**Evidence sources:** `evals/results/sprint-06.1-*.json` and preserved per-mission workspaces under `~/.local/share/virtual-insanity/workspaces/<run_id>/`.

---

## 1. Outcome Separation Across Sprint 6.1 Failures

Every failed run in Sprint 6.1 was inspected and classified into one of four distinct outcomes rather than a generic model failure bucket:

| Run / File | Task ID | Run ID | Outcome Category | Key Evidence |
| --- | --- | --- | --- | --- |
| `sprint-06.1-roundtrip-trial-3.json` | `qual-v1-desktop-artifact-roundtrip` | `c7e2073e-0a48-4718-af0c-45ae1a6767ef` | **3. Execution & verification succeeded; termination failed** | `semantic_ok=True`, `artifact_correct=True`, `desktop_import_ok=True`, `desktop_export_ok=True`, `sequence_ok=True`. Saved & exported exact content (`Total revenue for 2024 is 445. Token VI-RT-61.`). Failed solely because `primary_model_calls=23` vs `tool_proposals=20` (3 consecutive `InvalidModelResponseError`s -> `recovery_exhausted`). |
| `sprint-06.1-hybrid-v1-adaptive-eval-on.json` | `hybrid-v1-gui-to-data-simple` | `768bfbff-b3cb-4336-87c1-7d749c135148` | **1. Objective execution failed (incomplete second modality)** | `clicked=["Confirm", "Confirm"]`, `semantic_ok=True`, `programmatic_evidence=False`. First click succeeded on `Confirm`, but because `Confirm` produces no pixel change, `DesktopSession.click()` marked `action_outcome="uncertain"`, triggering a stalled repeat and recovery loop (`recovery_attempts=5`) before `text_transform` was ever called. |
| `sprint-06.1-hybrid-v1-adaptive-eval-on.json` | `hybrid-v1-desktop-editor-report` | `c4cfb2e1-4523-42aa-ada4-d0f5426b8947` | **1. Objective execution failed + termination protocol drop** | `saved=False, text_length=0`, `calls=16, tools=13` -> 3 `InvalidModelResponseError` calls -> `recovery_exhausted`. |
| `sprint-06.1-qual-trial-2.json` | `qual-v1-desktop-editor-report` | `101df2ea-796d-4cba-acbb-af6a1a91fae5` | **1. Objective execution failed (wrong field) + termination protocol drop** | `saved=True, text_length=0, saved_path="/home/viworker/missiVI-S61-APEX south pieron-report.txt"`. Model opened Save As before typing document text; vision model omitted `dialog`, bypassing `_is_save_or_file_dialog()` so content was typed into the pre-filled filename box. Subsequently hit 3 `InvalidModelResponseError`s (`calls=19, tools=16`). |
| `sprint-06.1-hybrid-v1-adaptive-eval-on.json` & `qual-trial-1/2` | `hybrid-v1-desktop-workflow-fresh`, `qual-v1-desktop-workflow-fresh` | `37c39413-...`, `d382828b-...`, `931dc1e4-...` | **1. Objective execution failed (unfocused typing & skipped menu)** | `clicked=["Publish"], field_value="", menu_choice=""`. Vision grounding located the static `Title` label rather than the editable `tk.Entry` box below it; typing produced `screen_changed=False` (`action_outcome="uncertain"`). Runtime evaluator fired `unconfirmed_text_entry` twice, but guidance did not distinguish label vs input rectangle or prevent repeating the same miss. |
| `sprint-06.1-roundtrip-trial-1/2.json` | `qual-v1-desktop-artifact-roundtrip` | `dd51a6d4-...`, `16029c70-...` | **1. Objective execution failed (token budget exhausted)** | `status=failed, error=budget_exceeded` at 98,280 / 99,234 tokens (`20–21` steps, `4–6` tool failures) before saving/exporting. |

---

## 2. Root Causes of Termination Protocol Failures

1. **Unconstrained native tool calling on long trajectories (`models/ollama.py`, `models/protocol.py`):**
   - `OllamaProvider._complete_native()` calls `/api/chat` with `tools` and no `format` JSON schema constraint.
   - After 13–20 assistant/tool turns, `qwen3-coder:30b` frequently outputs a plain-text completion summary with an empty `tool_calls` array.
   - `completion_from_native_message()` raises `InvalidModelResponseError("native tool response had no tool call")`.
2. **Deterministic identical-prompt retry loop at `temperature=0` (`core/agent.py`, `models/protocol.py`):**
   - On `InvalidModelResponseError`, `reason()` sets `last_error_class="invalid_model_response"` and a static `last_error_detail`.
   - `native_messages()` appends that single `user` message at the end of `messages`.
   - Between retry 1 and retry 2, the serialized request payload is **byte-for-byte identical**. At `temperature=0.0`, `qwen3-coder:30b` deterministically produces the exact same non-tool-call text until `MAX_RECOVERY_ATTEMPTS = 2` is exceeded (`recovery_exhausted`).
3. **Absence of structured-response repair:**
   - There is no bounded schema-enforced repair attempt (`format=action_schema_v2(...)`) when native tool calling omits `tool_calls` or omits `finish.disposition`.
4. **Absence of runtime-owned verified completion:**
   - Even when a trusted acceptance contract exists and all mandatory objectives, modality evidence, and artifacts are independently verified, the runtime still requires another model-generated `finish` call and fails the mission if the model drops the tool call.

---

## 3. Root Causes of Remaining Graphical Execution Failures

1. **Vision-only modal dialog detection (`desktop/session.py`):**
   - `_is_save_or_file_dialog()` relied exclusively on `qwen2.5vl:7b` scene JSON (`dialog`, `controls`, `visible_text`). When the vision model omitted the Save As dialog, the document-first guard did not fire and document text was typed into the pre-filled `mission-report.txt` filename field.
   - **Fix:** Query the active X11 window title via `xdotool getactivewindow getwindowname` in `DesktopSession.observe()` (already used in `start()`) as a deterministic, app-agnostic dialog signal.
2. **Label vs editable input box grounding ambiguity (`desktop/grounding.py`):**
   - Grounding `"Title"` targeted the static `tk.Label` text above the `tk.Entry` widget rather than the editable input box itself, leaving the entry unfocused.
   - **Fix:** Explicitly instruct grounding prompts to target the center of the editable input rectangle rather than static label text, and to inspect the top menu bar for menus (`File`, `Options`, `Edit`).
3. **No-pixel-delta button click misclassified as uncertain (`desktop/session.py`, `core/working_state.py`):**
   - Clicking a valid grounded button whose handler does not redraw pixels (e.g. `Confirm`) yielded `screen_changed=False` -> `action_outcome="uncertain"`, causing the model to re-click `Confirm` repeatedly instead of transitioning to `text_transform`.
   - **Fix:** Distinguish `action_outcome="attempted"` for executed grounded clicks with no pixel delta and expose `clicked_labels` in `working_state.desktop`.
4. **Under-specified runtime evaluator interventions (`core/verification.py`):**
   - `evaluate_runtime_finish()` returned only a short string without structured observation references, corrective action category, safety flag, or a `do_not_repeat` list of already-confirmed actions.
