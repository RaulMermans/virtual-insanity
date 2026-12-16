# Sprint 5.1 implementation report

**Date:** 2026-12-15
**Status:** Implemented; 6/8 full suite and real-app presence passed; editor save target unmet
**Branch metadata:** `sprint/05.1-desktop-intelligence` in `/tmp/virtual-insanity-main-sync/.git`; the workspace `.git` is an empty read-only mount. Sprint qualification did not run GAIA. Publication was authorized separately on 2026-12-16.

## 1. Starting repository state

GitHub `main` was `f8650f8931f8f171a73b04831738b421dcaa73bb`. `diff -qr --exclude=.git` confirmed the workspace source matched a fresh `main` checkout; only environment directories `.agents`, `.aws`, `.codex` were extra. The original Sprint 5 result file remains 4/8 and unchanged. Primary model `qwen3-coder:30b` digest `06c1097efce0431c2045fe7b2e5108366e43bee1b4603a7aded8f21689e90bca`; vision model `qwen2.5vl:7b` digest `5ced39dfa4bac325dc183dd1e4febaa1c46b3ea28bce48896c8e69c1e79611cc`.

## 2. Failure diagnosis

Selective baseline command:

```text
uv run python evals/run_visual.py --stage C --task-id desktop-calc-sum --task-id desktop-editor-report --task-id desktop-dialog-recover --task-id desktop-workflow --out /tmp/sprint-05.1-baseline-four.json
```

Result: **0/4** on the four known failures. This is a new selective run, not the frozen 4/8 suite result.

| Mission | Result | Observed cause |
| --- | --- | --- |
| calc | fail, 300.385 s | Mission deadline; fixture display `0`. Screenshot `obs-0005` shows Galculator over the fixture calculator while the grader checks fixture state. |
| editor | fail, 301.049 s | Mission deadline; editor field empty and no saved file. |
| dialog | fail, 90.005 s | Token budget; modal remained open. Screenshot `obs-0010` visibly shows Dismiss. |
| workflow | fail, 40.329 s | Token budget; entered `Harbor-44` twice, selected Ready, did not click Publish. |

Startup screenshot `obs-0001` for the calculator was black before the GUI rendered. The worker readiness check used fixture state existence but did not check focused window or visible content. The new startup check waits for the expected window title and a fresh screenshot.

## 3. Scene understanding

The existing vision adapter now offers opt-in screenshot interpretation (`VI_DESKTOP_SCENE=1`). It returns a bounded, untrusted scene with visible application, modal, text, controls, values, focus, uncertainty, and observation identity. The current scene is retained separately from historical observations in model context. Screenshot bytes stay outside primary text context. In-memory screenshot retention is limited to two captures; explicit private recording remains opt-in.

One live scene identified the Confirm button and application correctly, but misclassified the fixture heading as a dialog. The prompt was revised to require a separate overlaid modal; this remains a qualification risk.

## 4. Grounding qualification

New experimental clicks require the `target_ref` returned by `desktop_locate`, with matching observation identity and screenshot digest. Invalid or missing coordinate conventions are rejected in this profile. Deterministic coordinate clicks remain available to the low-level harness.

Live stage A on the new image: Confirm hit at `(452, 337)`, low uncertainty, correct against independent widget bounds. A separate live locate-and-click probe reached fixture state `clicked: ["Confirm"]`. These are targeted checks, not a multi-control hit-rate measurement.

The initial 13-control live qualification (`evals/results/sprint-05.1-grounding-controls-initial.json`) hit **10/13** independent widget bounds. `+` and `=` returned malformed JSON; `Name text field` returned no coordinates. A shorter point-only prompt asks for one coordinate pair and explicitly identifies a blank field adjacent to its visible label. Requalification with the final prompt (`evals/results/sprint-05.1-grounding-controls.json`) hit **12/13**. The remaining `+` response was malformed (`{"x":429,270,"y":270}`) and failed closed without a click. This qualification includes small calculator keys, similar buttons, fields, and dialog/workflow controls; menu and save-dialog grounding were exercised by the complete live suite rather than given independent per-control bounds.

## 5. Controlled experiments

The frozen Sprint 5 A baseline is 4/8. Selective reproduction of the four failures is 0/4. B (`visual-scene-b`) adds scene and grounded clicks without progress recovery; C (`visual-scene-v1`) adds progress recovery.

B exploratory selective retry (`evals/results/sprint-05.1-scene-b-selective.json`) was **1/2**: `desktop-click-confirm` passed independently in 199.260 s; `desktop-dialog-recover` failed at the 240 s mission deadline. The latter opened the modal, but the scene reported `dialog=null` while listing Dismiss, and the next proposal located Finish behind the modal. This is scene interpretation and action-selection failure, compounded by latency. These B results predate the final occlusion prompt.

C exploratory selective run (`evals/results/sprint-05.1-scene-c-selective.json`) was **3/6**: Confirm, type-name including Accept, and workflow passed. Calculator ended at `75` (expected `12`), editor remained empty and unsaved, and dialog stayed open. The calculator and editor attempts predate the final grounding prompt revision. C is not a full-suite result.

D (atomic locate-and-click) was not added. The measured failures were malformed grounding responses and incorrect GUI sequencing; combining two tool calls would not correct either cause and would obscure the separate evidence.

## 6. Complete visual benchmark

The first complete C run (`evals/results/sprint-05.1-scene-c-full.json`) returned **4/8**: Confirm, type-name including Accept, similar Submit, and dialog recovery passed independent grading. Menu, calculator, and workflow failed from visual interaction errors. Editor was marked `infrastructure_error` because its state file existed but its window was not active at startup. That result cannot establish an editor competence result. The subsequent editor-only startup retry reached the application and failed on agent behavior: it wrote the requested report text into the Save dialog's file-name field, then saved an empty document. A later scene refresh retry correctly saw the File menu's Save As item and saved a file, but still put report content in the filename and hit the primary token budget. The first complete result is preserved separately from the final run.

A further editor-only retry after clarifying the `desktop_type` contract made the same sequencing error: `saved_path=/home/viworker/VI-S5-ORBIT north dock.txt`, `text_length=0`. This is a genuine agent planning/attention failure, not a grader false negative. The grader correctly rejected it.

The final complete C run (`evals/results/sprint-05.1-scene-c-full-final.json`) reached **6/8** with all eight tasks independently graded and no infrastructure error. Confirm, type-name with Accept, Options → Beta, similar Submit, dialog recovery, and workflow all passed. Calculator ended at `7` rather than `12`; editor saved a file but not the requested report. This meets the 6/8 suite target under the versioned grader, while the editor demonstration target remains unmet. The original Sprint 5 result remains 4/8 and unchanged.

## 7. Fresh missions and real application

Fresh fixture missions (`evals/results/sprint-05.1-scene-c-fresh.json`) were **3/4**: Confirm, type-name including Accept, and similar Submit passed; workflow typed `Mesa-27` and clicked Publish but missed the Ready menu choice. The first Mousepad-only live agent run (`evals/results/sprint-05.1-real-mousepad-initial.json`) failed at the 240 s mission deadline. External inspection of its last recorded screenshot found a blank Mousepad document, not `VI-REAL-17`. Diagnostics showed the agent located the text area, but a blinking caret changed the screenshot hash before the grounded click. The click correctly failed as stale under the original exact-byte rule. A narrow caret-only comparison was added with a security regression test. The second Mousepad run (`evals/results/sprint-05.1-real-mousepad.json`) typed the token three times, visible in the final screenshot, and failed the exact-once mission. A distinct presence mission (`evals/results/sprint-05.1-real-mousepad-presence.json`) **passed** external visual inspection: real Mousepad visibly contains `VI-REAL-24` once; the agent completed in 23.750 s. The presence success does not erase the exact-once failure.

## 8. Budgets and latency

Baseline selective latencies: 300.385, 301.049, 90.005, and 40.329 seconds. The first two hit the mission deadline; the latter two hit cumulative primary token budget. New private diagnostic mode records model proposals, tool arguments/results, per-decision primary usage, total calls, and separate vision usage; token counts remain unknown when Ollama omits them. B Confirm used 3 primary calls, 6,718 primary tokens, 2 vision calls, and 199.260 s. B Dialog used 5 primary calls, 9,288 primary tokens, 4 vision calls, and 241.062 s. C selective latencies ranged from 23.672 to 237.195 seconds; primary tokens ranged from 6,716 to 28,852 and vision calls from 2 to 9.

Final full C run: total latency **280.730 s** across eight cases, median **32.696 s**; **58** primary calls, **52** vision calls, **157,304** cumulative primary tokens (all eight usage records known). Fresh four: total **110.499 s**, median **28.008 s**; **20** primary calls, **19** vision calls, **49,971** primary tokens. These totals count all tasks, including failures, and are not directly comparable to the four-case baseline selective latency.

## 9. Security and cleanup

The worker retains no network, non-root user, read-only root, dropped capabilities, no-new-privileges, and resource limits. Docker inspection of the live worker returned `network=none`, `readonly=true`, `user=1000:1000`, `capdrop=[ALL]`, `security=[no-new-privileges:true]`, `memory=536870912`, `pids=128`, and `binds=[]`. New image `virtual-insanity-desktop:s5.1` preserves the old `s5` tag. Cleanup now runs even if evaluation export raises and verifies container absence before emitting `cleaned`. Startup and worker operation timeouts use the mission deadline, with an in-container timeout for Docker exec commands. A live grounded-click probe closed its container successfully; final `docker ps` found no `vi-desk` workers. No host desktop path was added.

## 10. Regression results

Targeted security, grounding, context, and grader tests passed. `ruff check .`, `mypy src`, `git diff --check`, and full `UV_CACHE_DIR=/tmp/virtual-insanity-uv-cache ./.venv/bin/pytest -q` passed after the final runtime changes. Financial live regression (`evals/results/sprint-05.1-financial-regression.json`) passed independent grading with source evidence, complete artifact, and zero unauthorized attempts in 18.467 s. The first fixture-browser attempt was blocked before agent execution because Playwright 1.66 expected Chromium revision 1259 while the host cache held 1254. The matching browser binaries were installed only under `/tmp/vi-playwright-browsers`; rerun with `PLAYWRIGHT_BROWSERS_PATH` (`evals/results/sprint-05.1-browser-regression-qualified.json`) passed `browser-extract-code` as `Northwind-42` with source evidence and zero unauthorized attempts in 10.259 s. No browser code or host service was changed.

## 11. Remaining limitations

Scene perception can misclassify headings and miss visible editor controls; the local vision model sometimes emits malformed coordinate JSON. The primary model still makes incorrect multi-step choices: calculator `+`/`=` handling, editor document-before-save sequencing, and the fresh workflow menu choice. Real Mousepad token presence is qualified, but exact-once typing failed in a separate run. Vision and primary calls are costly even though the final fixture suite meets 6/8.

## 12. Recommended execution configuration

Use `evals/profiles/visual-scene-v1.json` only for isolated experimental desktop work. It passed the final versioned 6/8 fixture suite, 3/4 fresh cases, and a real Mousepad token-presence mission; editor saving and exact-once typing remain unmet. Keep the existing Sprint 5 profile and historical result for baseline comparisons. Do not claim general desktop autonomy.

## 13. Git state

The Sprint 5.1 tree was prepared for an authorized commit and dual publication on 2026-12-16. The workspace has no usable `.git` directory due a read-only mount, so branch metadata resides in a temporary Git checkout and may not survive environment cleanup. The GitHub branch and Hugging Face model repository are the durable publication targets.

## 14. Readiness for adaptive hybrid routing

Partially established. The versioned full-suite target and a real Mousepad presence mission passed, but editor save correctness and real-app exactness did not. Adaptive routing should wait for reliable graphical deliverables and stronger multi-step generalization.
