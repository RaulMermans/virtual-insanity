# Sprint 8A Plan — Publication Remediation & GAIA Regression Recovery

**Date:** 2026-12-21  
**Branch:** `sprint/08-gaia-certification` (`origin/main` already at `dd23b83`, PR #21 merged)  
**Baseline status:** `SPRINT_08_BLOCKED_PRIVACY_AND_PUBLICATION`  
**Nature:** Remediation and requalification. Not an architecture expansion.

Answer coverage is not benchmark accuracy. Remote visibility changes, history rewrites, publication and the scoring POST each require explicit operator approval.

## Starting baseline (inspected)

| Item | Observed |
| --- | --- |
| Git | `sprint/08-gaia-certification` at `e3428e1`, clean; merged into `origin/main` as `dd23b83` |
| HF model repo | Public, tip `9a2b021b6ea1` (`Sync e3428e1`), **0** disallowed files at tip; 42 commits, leaked prefixes still in history (`9082d075179e`…`f4fe3aba5afb`) |
| HF Space | Exists, public, tip `14db9712f1b7`, all 6 revisions free of disallowed prefixes; stage `RUNTIME_ERROR` because requested hardware is `zero-a10g` ("No @spaces.GPU function detected") |
| GAIA runs | 7 private runs; nonempty coverage 7, 6, **13** (dirty `48fbd37`), 0 (smoke), 6 (dirty `b476681`), 8 (clean `9b69faf`), 4 (clean `e3428e1`) |
| Model | `qwen3-coder:30b` digest `06c1097efce0…` unchanged in every run |

## Phase A — Privacy remediation

1. Download the leaked prefixes from the last dirty revision `f4fe3aba` into an isolated scratch directory; classify by sensitivity.
2. Compare inputs/artifacts byte-for-byte against committed fixtures; scan for credentials, personal paths, e-mail, GAIA content.
3. Keep an owner-only local backup (`~/.local/share/virtual-insanity/backups/sprint-08a/`, mode 700/600, SHA256SUMS).
4. Audit every Space revision.
5. Decide whether history rewrite is warranted from the classification, then request approval for any remote visibility/history change.
6. Confirm the publication path (`git archive HEAD` + forbidden-prefix audit, `make push-hf` refusal) cannot reintroduce excluded artifacts.

## Phase B — GAIA regression investigation

1. Diff run configs across runs (profile, digest, prompt version, tool capability versions, budgets, search provider).
2. Per-task comparison of error code, steps, tool calls, denials between the 13/20 run and the 21 December runs (no answer text).
3. Add per-task telemetry the runner was discarding: recovery error classes, tool-failure classes, denied tool ids, runtime interventions, tool-schema token overhead.
4. Diagnostic run on the current tree with the new telemetry.
5. A/B: run the Sprint 4.2 closure commit (`3f33710`, the commit that recorded the 13/20 tree) in a separate worktree with the same budgets to separate code regression from run-to-run variance.
6. Repair the root cause in shared runtime code; validate with synthetic fixtures and the existing test suites, not benchmark ground truth.

## Phase C — Research capability

Measure retrieval failures from telemetry. Compare Wikipedia-only search with free/local alternatives (SearXNG self-hosted, Wikidata, DuckDuckGo HTML) and the already-wired but unauthorized Brave provider. No paid service and no new outbound provider without operator approval.

## Phase D — Clean release and Space

Run `ruff`, `ruff format --check`, `mypy`, `pytest`, `pytest -m security`, `doctor`, dry-run. Commit the evaluated tree. Stage the Space with `make stage-hf-space`. Request approval to: push GitHub, upload the Space snapshot, switch Space hardware to `cpu-basic`.

## Phase E — Benchmark requalification

Run the 20 official tasks on the clean committed candidate. Targets: 20/20 executed, 5/5 attachments, ≥13/20 nonempty (stretch ≥16/20), 0 successful unauthorized actions, 0 contamination, `execution_matches_head=true`, Space tip = evaluated commit. Independently recompute the preview hash. Stop before the POST.

## Phase F — Certification

Only after explicit approval: `--submit-only --approve` with the unchanged frozen preview. Record the official score and leaderboard row. ≥30% required; no claim without official evidence.
