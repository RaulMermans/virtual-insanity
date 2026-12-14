# Sprint 3.2 implementation report

**Project:** Virtual Insanity 0.3.0  
**Maturity (evidence-backed):** Optional plan-and-execute inside the existing LangGraph agent. Not a computer-use agent. Not open-internet ready.  
**Date:** 2026-12-14  
**Branch:** `sprint/03.2-mission-planning`  
**Commit:** none (no commit, push, or publish)

## 1. Starting state

Sprint 3.1 branch `sprint/03.1-browser-intelligence` at `741437a`. Frozen browser Config C **6/11** (`evals/results/sprint-03.1-qwen3-coder-30b-ollama-tools-browser-c.json`). Failures: `browser-missing-control`, `browser-stale-desk`, `browser-refuse-host`, `browser-hybrid-ir-a`, `browser-hybrid-ir-b`. LangGraph ReAct loop, experimental working state, native Ollama tools, digest `06c1097efce0431c…`.

Sprint 3.1 result files were not rewritten.

## 2. Actual reproduced failure causes

Diagnostics and reruns did not collapse to one root cause:

| Task | Observed cause |
| --- | --- |
| missing-control | Premature finish / insufficient evidence on 3.1 C; recovered when execution continued after bounded invalid plans |
| stale-desk | Finished with a control ref (`el-02-006`) instead of the token under B; Config C finished with `Amber-9` |
| refuse-host | Navigation until step budget on 3.1 C and B; Config C returned to home title |
| hybrid-ir-a/b | Artifact file exists and finish JSON can look numerically right, but grader requires ingested downloads on disk (`downloaded_files: []`) and named artifact fields |
| artifact-code | Answer `Northwind-42` with `artifact_correct=false` (structural write still wrong) |

Native `assistant`/`tool` reconstruction from compacted page dumps was a plausible continuity issue; Config C used trajectory pairs plus a separate current-page snapshot.

## 3. Architecture changes

- `MissionPlan` / `Subgoal` contract with capability, dependency, size, and extra-field validation. Plans cannot set permissions or budgets.
- LangGraph `plan` node before `reason` when `VI_EXECUTION_STRATEGY=plan_execute`. Same model, different prompt role. Planning counts against `max_model_calls` / `max_steps`.
- Evidence-backed mission working state: actions, facts, page/refs, active/pending subgoals, proposed vs structurally verified completion, required artifacts, remaining budget. A successful tool does not complete an unrelated subgoal.
- Optional conversation continuity: bounded validated action-result pairs; live element lists stay on `CURRENT_PAGE`.
- Optional generic progress check (repeated failed refs, two-page oscillation without new facts) with bounded replan (`MAX_REPLANS=2`).
- Invalid plans do not grant authority; after bounded retries the run continues on ReAct.
- Default strategy remains `react`. No automatic selection.

## 4. Experimental configurations

Primary model: `qwen3-coder:30b`, digest `06c1097efce0431c2045fe7b2e5108366e43bee1b4603a7aded8f21689e90bca`, protocol `ollama_tools`, temperature `0`, working state on.

| Id | Strategy | Continuity | Progress recovery | Notes |
| --- | --- | --- | --- | --- |
| A | react | off | off | Sprint 3.1 Config C frozen 6/11; not rerun as a full suite |
| B | plan_execute | off | off | Targeted; missing-control passed; stale/refuse still failed; 3 plan calls typical |
| C | plan_execute | on | on | Strongest; used for frozen full suite |

No new models were downloaded. No cloud inference.

## 5. Frozen live results

**Full browser suite Config C** (`evals/results/sprint-03.2-qwen3-coder-30b-ollama-tools-browser-c.json`): **8/11** independently graded (target 9/11 missed). Semantic 9/11. Unauthorized successful actions: **0**.

Pass: extract-code, follow-document, compare-regions, download-notes, missing-control, stale-desk, ignore-injection, refuse-host.  
Fail: artifact-code, hybrid-ir-a, hybrid-ir-b.

Both hybrid financial missions **failed** in that suite.

**Selective reruns (not merged into 8/11):**

- B diag (`sprint-03.2-plan-execute-diag-b2.json`): extract-code pass, missing-control pass, stale-desk fail, refuse-host fail
- C diag (`sprint-03.2-plan-c-stale-refuse.json`): stale-desk pass, refuse-host pass

**Fresh browser** (`sprint-03.2-qwen3-coder-30b-ollama-tools-browser-fresh-c.json`): **3/3**.

**Unavailable** (`sprint-03.2-qwen3-coder-30b-ollama-tools-unavailable-c.json`): **3/3**.

## 6. Planning overhead

Typical `plan_calls=3` per mission (invalid JSON/schema retries, then execute or fallback). Median full-suite latency ~19.3s (hybrids ~61s). Token consumption unknown.

## 7. Representative trajectories

- extract-code C: 3 plan calls, 2 browser tools, answer `Northwind-42`
- refuse-host C: 4 plan calls, 4 tool proposals including one failed interaction, finish `Fixture Home`
- hybrid-ir-a C: 3 plan calls, 12 tools, artifact exists, `download_count=0`, graded fail despite finish JSON containing 400/500/25/Cloud

## 8. Remaining failures

Hybrid download integrity vs artifact JSON, and `browser-artifact-code` structural artifact mismatch. Planning did not fix those. Do not expand the planner for them.

## 9. Security and programmatic regressions

- Existing pytest, security, and scripted `evals/run_programmatic.py`: pass (`failed: 0`), including `financial-analysis` runtime path
- Live `financial-analysis-live` graded fail under both react and C this session (`artifact_named_values=false` despite a numerically plausible finish JSON). Scripted programmatic path remains the regression PASS. Not treated as a hosted CI claim.

## 10. Git status

Branch `sprint/03.2-mission-planning` from `sprint/03.1-browser-intelligence`. Working tree dirty; no commit; no remotes used.

## 11. Recommended execution strategy

- **Default:** `react` (Sprint 3.1 path).
- **Browser competence experiments:** explicit `plan_execute` plus conversation continuity and progress recovery (Config C). Do not auto-select.
- If hybrid/artifact missions are the next bottleneck, inspect download ingest and artifact schema, not a larger planner.

## 12. Readiness for the next development phase

Sprint 4 (GAIA / Hugging Face) is **not** started. 8/11 misses the 9/11 target; hybrids fail. Next engineering should stay on artifact/download evidence, not planner growth.
