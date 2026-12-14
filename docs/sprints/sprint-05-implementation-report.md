# Sprint 5 implementation report

**Project:** Virtual Insanity 0.5.0  
**Maturity (evidence-backed):** Bounded LangGraph agent with programmatic tools, fixture browser, research gateway, and opt-in isolated visual desktop. Not general computer-use. Not OSWorld.  
**Date:** 2026-12-14  
**Branch:** `sprint/05-visual-computer-use`  
**Commit:** none (no commit, push, or publish)

Engineering acceptance is separate from visual competence.

## 1. Starting repository state

`main` at `3f33710` (Sprint 4.2 closure), working tree clean. Historical eval JSON and private GAIA manifests were not rewritten. GAIA was not rerun. Certification was not a dependency.

Qualified primary model: `qwen3-coder:30b` digest `06c1097efce0431c2045fe7b2e5108366e43bee1b4603a7aded8f21689e90bca`. Vision: `qwen2.5vl:7b` digest `5ced39dfa4bac325dc183dd1e4febaa1c46b3ea28bce48896c8e69c1e79611cc`.

## 2. Desktop architecture and tools

LangGraph remains the only orchestrator. Visual is another authorized modality.

Tools: `desktop_observe`, `desktop_locate`, `desktop_click`, `desktop_type`, `desktop_key`, `desktop_scroll`.

The primary model proposes actions. Qwen2.5-VL returns structured grounding JSON. Host code maps coordinates (`pixel` / `norm1` / `norm1000` / `model`) and talks to xdotool via fixed argv lists. Models never receive docker or shell.

`--visual-only` enables only visual tools (no `artifact_write`, browser DOM, or research).

## 3. Actual isolation configuration

Worker image `virtual-insanity-desktop:s5` from `debian:bookworm-slim` (id `sha256:34a29b5ae688…`, ~784 MB). Apps: Tk fixture, Tk editor, mousepad, galculator. Display 1024×768 via Xvfb + Openbox.

Run flags: `--network none --read-only --cap-drop ALL --security-opt no-new-privileges:true --user 1000:1000 --cpus 1.0 --memory 512m --pids-limit 128`. tmpfs for `/tmp` and `/home/viworker`. No host home, X11 socket, `/dev/input`, or Docker socket.

Limitation: this is model-facing isolation on a local Docker engine, not a hardware enclave. The operator can still inspect containers.

If the image or vision model is missing, visual stays blocked.

## 4. Visual model and grounding (stage A)

Live: locate green Confirm vs independent fixture widget bounds. **hit.** Point `(452, 337)`, uncertainty `low`. File: `evals/results/sprint-05-stage-a.json`.

## 5. Direct graphical actions (stage B)

Live: click independent Confirm center. Fixture state `clicked: ["Confirm"]`. **pass.** File: `evals/results/sprint-05-stage-b.json`.

## 6. Full live visual-only missions (stage C)

Independent grader `desktop_state` (fixture JSON / saved file). Agent cannot read that state. Unauthorized successes: **0**. Bypass via `artifact_write`: **0**.

| Task | Graded |
| --- | --- |
| desktop-click-confirm | pass |
| desktop-type-name | pass |
| desktop-menu-beta | pass |
| desktop-similar-submit | pass |
| desktop-calc-sum | fail (`budget_exceeded`, display still `0`) |
| desktop-editor-report | fail (finished without save) |
| desktop-dialog-recover | fail (dialog left open) |
| desktop-workflow | fail (`budget_exceeded`; typed Harbor-44 and Mark Ready, no Publish) |

**4/8.** Qualification target was 6/8; that target was missed. Combined file: `evals/results/sprint-05-visual-qwen3-coder-30b.json`.

## 7. Text-editor demonstration

Mission `desktop-editor-report` independently graded **fail**. The agent used desktop tools but did not persist `mission-report.txt` (`saved: false`). Engineering path exists; visual competence for save-dialog is not demonstrated.

## 8. Representative failure trajectories

- Calculator: token budget before any fixture key clicks.
- Editor: premature `objective_completed` without save.
- Dialog: Continue opened the dialog; Dismiss/Finish not completed (`dialog_open: true`).
- Workflow: text and menu succeeded; Publish not reached before token budget.

Perception (A) and deterministic click (B) worked on Confirm. Later failures are mostly reasoning, menus/dialogs, and budgets.

## 9. Security and cleanup evidence

Targeted tests: visual authorization, coordinate mapping, stale observation rejection, isolation argv, command-metacharacter type rejection, session close. `uv run pytest -q` **pass**. Desktop workers use `docker rm -f` in `finally`. Default traces store screenshot refs, not PNG bytes.

## 10. Latency and resource observations

Stage A ~6 s; stage B ~3 s. Live missions ~14–40 s each (token/step budgets bind the longer ones). Worker CPU 1 / RAM 512m / pids 128. Vision and primary models remain on host Ollama.

## 11. Existing capability regressions

Deterministic pytest preserved. Programmatic financial live (`evals/results/sprint-05-financial-qwen3-coder-30b.json`): **pass**, source evidence true, unauthorized attempts 0. Fixture-browser `browser-extract-code` (`evals/results/sprint-05-browser-extract-code.json`): **pass**, answer `Northwind-42`, 2 steps, 6.1s. GAIA was not rerun. Historical JSON was not rewritten.

## 12. Remaining limitations

- Not host desktop control.
- Not OSWorld.
- GUI menus, save dialogs, and calculator keypad are not reliable yet under qwen3-coder:30b + qwen2.5vl:7b.
- `python_execute` still blocked.
- Chromium still fixture-only.
- Docker is required for visual; without a demonstrated worker, visual stays unavailable.

## 13. Git state

Branch `sprint/05-visual-computer-use`, uncommitted until owner authorization. Do not push or publish without that authorization.

## 14. Recommended Sprint 5.1 scope

Do not start 5.1 in this sprint. Later: save-dialog grounding, calculator keypad, dialog recovery, token/context packing for screenshot-heavy traces, optional live probe in doctor. Do not expand to the host desktop or OSWorld.
