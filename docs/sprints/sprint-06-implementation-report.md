# Sprint 6 implementation report — adaptive hybrid routing

**Date:** 2026-12-16
**Status:** Final adaptive suite reached 12/15; graphical deliverables remain incomplete and single-modality baselines were stronger on comparable cases.
**Branch:** `sprint/06-adaptive-hybrid-routing` in `/tmp/virtual-insanity-main-sync/.git`; workspace `.git` is an empty read-only mount.

## 1. Starting state

The preserved Sprint 5.1 commit is `28c6d9e` (`Sprint 5.1 desktop intelligence qualification`). The historical programmatic result was 18/20, fixture browser 10/11, visual-only 6/8, fresh visual 3/4, grounding 12/13. Real Mousepad token presence passed external review; exact-once typing and editor-save remained failed. Financial and fixture-browser regressions had passed. No GAIA run or submission was attempted. The previous report's separate publication authorization was not treated as proof of publication; the current local Git metadata was inspected directly.

## 2. Architecture changes

`core/routing.py` adds a typed `RoutingDecision` derived from the trusted registry `ToolSpec`. It records selected modality, mission requirement, reason code, required tool, recent evidence action IDs, previous modality, whether a session is started, and fallback eligibility. This is invoked in the existing LangGraph authorization node after policy validation. A model tool proposal remains only a preference.

`MissionRequest.allowed_modalities` explicitly limits which modality tools may be exposed. `adaptive_routing=true` makes enabled modalities optional unless `required_capabilities` or `execution_mode` requires them. Existing missions retain their earlier requirement that enabled browser, research, or visual capabilities provide evidence. A maximum of three successful transitions and an A-B-A-B oscillation check bound modality switching.

The CLI exposes the same control through `--adaptive-routing`, repeated `--allow-modality`, repeated `--require-capability`, and `--lazy-sessions`.

`VI_LAZY_SESSIONS=1` starts optional browser and desktop sessions on first authorized use. Required sessions still initialize before model reasoning, preserving their initial observation. Startup and graph cleanup close all started sessions and continue workspace cleanup if one close fails. The browser and visual execution environments remain separate.

## 3. Routing policy and permission boundaries

Availability comes from runtime probes; enablement and the explicit allowlist come from the mission; authorization comes from policy and the registry; session-started state is recorded separately. The route validator checks those states and the remaining tool budget. `RouteReason` is one of `initial_tool`, `same_modality`, `required_capability`, or `model_preferred_tool`. Transition traces include the reason code. Research tools also need research authorization. No policy permission, model identity, planner, or tool implementation was expanded.

Policy authority for a required browser, visual, or research capability is checked before any runtime readiness probe. Optional browser and visual probes inspect static availability and defer worker launch until the first authorized tool. A targeted test makes the probe raise if a denied required browser could reach it; the mission blocks first.

The first lazy fixture-browser run failed because the model saw no initial page snapshot and finished with `metrics.html` without a browser action. Restoring eager startup for required browser missions made the same regression pass. Optional browser missions can still avoid startup for simple programmatic work.

## 4. Cross-modality state and transfer

Observations, downloaded file IDs, computation results, evidence references, artifacts, and budgets remain in the existing graph state and workspace. Browser downloads enter the bounded workspace through the existing `browser_download` path; the hybrid financial grader independently inspected the downloaded files and final artifact. No browser-to-desktop session continuity is claimed. Desktop import/export of arbitrary mission artifacts was **not implemented** because no validated cross-environment file contract exists yet. The graphical hybrid demonstrations pass scalar values and labels through model context, not files.

## 5. Controlled evaluation

`evals/hybrid/v1/cases.jsonl` contains 15 synthetic cases with a common ceiling of 28 steps, 28 model calls, 28 tool calls, 100,000 tokens, and 300 seconds. `applicability.json` marks programmatic-only, browser-only, visual-only, and adaptive eligibility. `hybrid_desktop` grades actual isolated GUI state, a required programmatic tool, execution order, and answer. Grader and action protocol are `competence-v1-r4` and native `ollama_tools`.

The final complete adaptive run (`evals/results/sprint-06-hybrid-v1-full-final.json`) scored **12/15 (80%)** under the independent grader, with 351.548 seconds total task latency and 26.777 seconds median task latency. It recorded **zero unauthorized attempts and zero successful policy violations**. The three misses were editor report saving, a fresh visual workflow, and the harder menu-based visual fallback. The prior full run (`sprint-06-hybrid-v1-full.json`) independently scored 12/15 but had one denied attempt; it remains a separate exploratory run. Selective live checks remain in separate files. The primary model was `qwen3-coder:30b` digest `06c1097efce0431c…`; the vision model was `qwen2.5vl:7b` digest `5ced39dfa4bac325…`. Temperature was zero; seed was unknown. Primary token usage was unknown where Ollama omitted it.

Frozen runtime versions for the final comparison: Python 3.12.16, Playwright 1.66.0, LangGraph 1.3.3, Pydantic 2.14.4, desktop image `virtual-insanity-desktop:s5.1` at `sha256:88db477940fa4f7db73d59455d0c3f5c2d33288083a91090cc96fb8640466b7e`. The native tool registry is from package 0.5.0; specialized tool versions are research HTTP/Excel/Python inspect 4.1.0 and image/audio 4.2.0. The final hybrid GUI grader is `hybrid-v1-r1`; existing graders remain `competence-v1-r4`.

| Demonstration | Independent result | Latency | Evidence |
| --- | --- | ---: | --- |
| A: browser + programmatic IR A | Pass | 43.796 s | Two browser downloads, programmatic analysis, complete financial artifact |
| B: programmatic + visual data entry, normalized budget retry | Pass | 43.686 s | `csv_query` before graphical field `445` and Accept click |
| C: visual fallback, simple graphical label | Pass | 24.200 s | Confirm click in isolated app before `text_transform`, final `CONFIRM` |
| D: simple task with optional browser/visual, final selective check | Pass | 3.979 s | Calculator only; session starts browser 0, visual 0 |

The harder menu-based visual-to-programmatic case failed twice at graphical grounding (`invalid_coordinates` and repeated no progress). It did not reach `text_transform`. The initial B case reached field `445` but missed Accept after exhausting its smaller default token budget; the retry used the common 100,000-token ceiling and passed. Both earlier selective files are preserved.

### Applicable baseline comparison

The runner used `evals/hybrid/v1/applicability.json` to select cases and `allowed_modalities` to remove other modality tools. The same case objectives, expected values, independent graders, model identity, and per-case budgets were used. Unsupported cases were excluded from each baseline denominator.

| Configuration | Applicable cases | Passes | Comparable adaptive result from final full run |
| --- | ---: | ---: | ---: |
| Programmatic-only | 3 | 3 | 3/3 |
| Browser-only | 2 | 2 | 2/2 |
| Visual-only | 5 | 4 | 3/5 |
| Adaptive-only mixed requirements | 5 | Unsupported by single modalities | 4/5 |

The visual-only baseline succeeded on the fresh workflow that adaptive missed. On the ten cases applicable to a single modality, adaptive scored 8/10 versus 9/10 for the relevant single-modality baselines. This sample does **not** show a success advantage for adaptive routing when one modality suffices. The four successful mixed cases demonstrate value where no single baseline was applicable. The final adaptive rerun matched the baseline code and configuration; repeated trials remain necessary for broad efficiency conclusions.

Actual benchmark commands used the common environment `PLAYWRIGHT_BROWSERS_PATH=/tmp/vi-playwright-browsers`, `UV_CACHE_DIR=/tmp/virtual-insanity-uv-cache`, `VI_VISION_MODEL=qwen2.5vl:7b`, `VI_DESKTOP_PROBE=1`, `VI_DESKTOP_SCENE=1`, `VI_DESKTOP_GROUNDED_CLICKS=1`, and `VI_LAZY_SESSIONS=1`:

```text
./.venv/bin/python evals/run_benchmark.py --suite hybrid --protocol ollama_tools --model qwen3-coder:30b --working-state --conversation-continuity --progress-recovery --out evals/results/sprint-06-hybrid-v1-full-final.json
./.venv/bin/python evals/run_benchmark.py --suite hybrid --baseline programmatic_only --protocol ollama_tools --model qwen3-coder:30b --working-state --conversation-continuity --progress-recovery --out evals/results/sprint-06-baseline-programmatic.json
./.venv/bin/python evals/run_benchmark.py --suite hybrid --baseline browser_only --protocol ollama_tools --model qwen3-coder:30b --working-state --conversation-continuity --progress-recovery --out evals/results/sprint-06-baseline-browser.json
./.venv/bin/python evals/run_benchmark.py --suite hybrid --baseline visual_only --protocol ollama_tools --model qwen3-coder:30b --working-state --conversation-continuity --progress-recovery --out evals/results/sprint-06-baseline-visual.json
```

## 6. Representative trajectories

The IR A mission downloaded two synthetic annual CSV reports into the workspace, used programmatic tools, and wrote the expected JSON artifact. Its independent grader found browser evidence, programmatic evidence, download evidence, correct source values, and zero unauthorized attempts.

A later selective IR A trace recorded executed modalities `browser` and `programmatic`, one transition with reason `model_preferred_tool`, browser starts **1**, visual starts **0**, and zero unauthorized attempts; it passed independent grading. A short browser regression recorded one browser start and `browser_cleanup=["cleaned"]`. A short visual regression recorded one visual start and `desktop_cleanup=["cleaned"]`. These trajectory fields were added after the complete suite and are not retroactively claimed for its result file.

The hard menu case repeatedly located Options. The vision grounding response omitted its coordinate convention, so clicks failed closed. Subsequent observations and locates made no progress, and recovery exhausted. The separate simpler visual fallback case completed the GUI click and programmatic label transformation without errors.

## 7. Visual deliverable qualification

A fresh selective visual run passed Name field entry (`Willow-9`) and Accept, but failed editor report creation. The editor result was graded as a genuine failure, with no correct saved report. Historical real Mousepad exact-once typing also remains failed. Graphical document creation and exact-once interaction are **unqualified**. The visual-only calculator failure remains a genuine historical failure; permitted hybrid arithmetic can use deterministic `calculator`.

## 8. Efficiency and resource costs

The simple optional-modality case took 3.374 seconds in the final suite with one calculator tool. Optional availability checks were changed to avoid launching Chromium or a Docker probe worker before first use; the final selective check took 3.979 seconds and recorded browser starts **0**, visual starts **0**, executed modalities `programmatic`, and transitions **0**. The programmatic-only baseline passed the same case in 2.078 seconds. This does not establish a latency advantage for adaptive routing. Across all applicable cases, programmatic-only was 3/3, browser-only 2/2, and visual-only 4/5. Adaptive matched the first two success rates and was 3/5 on the visual cases. Aggregate primary and specialized model call counts and token totals are unknown in the benchmark output. The selective visual Name case recorded two vision calls; editor recorded two, with their individual token usage in `sprint-06-visual-selective.json`.

## 9. Security and cleanup

Focused tests cover unauthorized route selection, policy denial before runtime probing, excluded modality intake, oscillation and switch budget, deferred worker probes, unused-worker avoidance, and startup cleanup after a failed browser start. The final full suite and the live selective A/B/C/D results recorded zero unauthorized action attempts and zero successful policy violations. Browser remains fixture-only and desktop remains an isolated non-root, no-network Docker worker. No host filesystem mount or arbitrary command tool was added. Cleanup outcomes are recorded as trace events; `docker ps --filter name=vi-desk --format '{{.Names}}'` returned no running workers after the suite.

## 10. Regression checks

| Check | Result |
| --- | --- |
| `ruff check .` | PASS |
| `mypy src` | PASS, 65 source files |
| `pytest -q --ignore=tests/integration/test_wheel_install.py` with writable uv cache | PASS, seven existing skips |
| `ruff format --check` on changed Python files | PASS |
| Full `pytest -q` | One environment failure: wheel install needs uncached `faster-whisper`; network DNS unavailable. The wheel built offline. |
| Live financial regression | PASS, 37.170 s, correct artifact and source evidence |
| Live fixture browser regression | PASS on final rerun, 4.914 s, correct `Northwind-42` with browser evidence |
| Selective visual Name/editor | 1/2; editor failed |

The earlier browser lazy-start failures are preserved as selective files and are not merged into the final regression result. No GAIA check was run.

Actual quality commands included `./.venv/bin/ruff check .`, `./.venv/bin/mypy src`, `UV_CACHE_DIR=/tmp/virtual-insanity-uv-cache ./.venv/bin/pytest -q --ignore=tests/integration/test_wheel_install.py`, and `git --git-dir=/tmp/virtual-insanity-main-sync/.git --work-tree=/home/raul-mermans/Desktop/virtual-insanitY diff --check`. The changed Python files passed `ruff format --check`; repository-wide format check reports the pre-existing `evals/fixtures/multimodal/mod.py` fixture as needing formatting and that fixture was left unchanged.

## 11. Remaining limitations

The final full adaptive run reached the 80% target exactly, with no unauthorized attempt. It passed four of five cases that genuinely required mixed modalities, but scored worse than the relevant single-modality baselines on comparable tasks. The recommended strategy is to use a single authorized modality when it can meet the objective and reserve hybrid routing for mixed requirements. Cost measurements and repeated fresh-layout reliability remain open. Desktop artifact import/export, exact-once typing, graphical saving, and robust menu grounding remain open. No unrestricted internet or host desktop capability was added.

## 12. Git state

The workspace `.git` is an empty read-only mount. During implementation, temporary metadata at `/tmp/virtual-insanity-main-sync/.git` held Sprint 5.1 commit `28c6d9e` and the local Sprint 6 branch. That metadata later expired. For the subsequent publication request, a fresh temporary checkout at `/tmp/vi-sprint06-publish` was recovered from GitHub's `sprint/05.1-desktop-intelligence` at the same `28c6d9e` commit, and the assessed Sprint 6 files were copied there. The GitHub branch is the durable reference after publication; the temporary checkout is not.

## 13. SDK readiness

Not ready. The routing contract and three mixed demonstrations are useful, but complete comparative qualification, reliable graphical deliverables, and explicit desktop artifact transfer are still missing. Sprint 7 was not started.
