# Sprint 10.1 Plan — Computer-use technology evaluation and execution architecture

**Date:** 2026-12-26
**Base commit:** `550d56b` (`main`)
**Nature:** Investigation, design, and preparation. No inference, no weights, no real desktop, no hardware claim. The Sprint 10 offline freeze stays in force; only defects may change the runtime.

| Phase | Output | Accepted when |
| --- | --- | --- |
| A. Audit | Capability map in the report | Every row points to evidence |
| B. NOCA | `docs/integrations/noca-assessment.md` | 15 questions answered from pinned source; one recommendation |
| C. FlashCUA, Skydive | `docs/integrations/flashcua-skydive-assessment.md` | Reusable and hardware-bound techniques separated; no borrowed speed claims |
| D. Models | `docs/evals/model-qualification-matrix.md` | Five candidates at most, with sources and unknowns |
| E. Architecture | ADR 0017 | Extends existing interfaces; one policy boundary |
| F. Operating model | `docs/AUTONOMY.md` | Missions cannot widen their own permission |
| G. Campaign | `evals/hardware/`, runbook | Rehearsal passes; wrong runs fail; results cannot be overwritten or claimed |
| H. CI | Workflow and report | Real status stated; no test weakened |
| I. Roadmap | `docs/ROADMAP.md` | Every step has a measurable end |

**Baseline before changes:** lint, format, and types pass; the suite passes with 28 skips in the container.
