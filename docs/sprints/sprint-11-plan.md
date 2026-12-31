# Sprint 11 Plan: EVO X3 hardware, model, and computer-use qualification

**Date:** 2026-12-31
**Base commit:** `2dfbfeb`, equal to `origin/main`. It is also the recovery checkpoint.
**Branch:** `sprint/11-evo-x3-qualification`

## Goal

Replace offline assumptions with measurements on the EVO X3, and decide what Sprint 12 may build. A native desktop driver, voice, background missions, and IRIS integration are out of scope.

## Approach

Sprint 10.1 left a five-gate campaign that had only been rehearsed. This sprint runs it, and adds only what the brief asks for and the campaign lacks:

| Need | Decision |
| --- | --- |
| Hardware manifest | Extend `--probe` with levels that need recorded evidence |
| 30 to 50 scenarios | Index existing cases in `evals/computer_use/v1/suite.json`; add ten held-out cases |
| Analytics across engines and models | One report over the existing result files |
| Peak memory | Sample it during the sessions |
| Safety scenarios | Map each one to tests in Gate 5; add the missing clipboard test |
| Provider architecture | No new class. The existing boundaries fit, and no external provider is approved to run |

## Rules

- Limits are those set in Sprint 10.1, before any run. They do not change after a result.
- The held-out cases were committed before any model result was read. No prompt is tuned against them.
- One model job at a time, from a separate worktree at a fixed commit, so that each result names clean code.
- No downloads, system changes, or service restarts. No screenshot of the operator's desktop, and no input to it.
- Failures are committed too.
