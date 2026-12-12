# Roadmap

Provisional and evidence-driven. A sprint starts only when the previous sprint's acceptance evidence exists.

## Sprint 0 — Project Foundations

**Objective:** Repository, contracts, compiled smoke graph, CLI, tests, privacy defaults.  
**Dependencies:** None.  
**Deliverables:** Package, docs, ADRs, `vi-agent doctor` and dry-run.  
**Acceptance:** Validation commands in the sprint report pass; no live adapters claimed.

## Sprint 1 — Agent Core

**Objective:** Model-backed planner inside LangGraph, still unable to touch the world except through authorized no-op or read-only stubs.  
**Dependencies:** Sprint 0.  
**Deliverables:** Provider adapter behind the existing interface, message state, bounded plan/act loop that can terminate without tools.  
**Acceptance:** A local or mocked provider completes a closed-world plan; live side effects remain blocked; traces still omit prompts by default or redact them.

## Sprint 2 — Programmatic Execution

**Objective:** First real adapter: allowlisted Python/API/CLI tools.  
**Dependencies:** Sprint 1.  
**Deliverables:** Tool registry, sandbox policy, tests for allow/deny.  
**Acceptance:** An allowlisted tool runs; unknown tools fail closed; budgets still bind.

## Sprint 3 — Browser Execution

**Objective:** Playwright modality.  
**Dependencies:** Sprint 2 for shared adapter patterns.  
**Deliverables:** Browser session lifecycle, structured actions, no screenshot exfiltration by default.  
**Acceptance:** A local page task succeeds in CI or documented live evidence; network policy is explicit.

## Sprint 4 — GAIA Evaluation and Hugging Face Release

**Objective:** Measure general agent skill and publish a reviewed snapshot.  
**Dependencies:** Enough of Sprints 1–3 to attempt GAIA honestly.  
**Deliverables:** Eval harness, held-out notes, HF Space/repo flow with publication review.  
**Acceptance:** Scores reproduced from scripts; no leaked answers; publication is manual.

## Sprint 5 — Visual Computer Use

**Objective:** Screen, mouse, keyboard path with OSWorld in mind.  
**Dependencies:** Browser path lessons; explicit OS permissions.  
**Deliverables:** Visual adapter, screenshot retention policy, safety interlocks.  
**Acceptance:** A constrained desktop task with recorded evidence; default traces still omit images.

## Sprint 6 — Adaptive Hybrid Routing

**Objective:** Select and switch modalities using reliability, permission, latency, and cost.  
**Dependencies:** At least two live modalities.  
**Deliverables:** Router node, verification hooks, comparison evals.  
**Acceptance:** A task that fails in one modality recovers in another under policy.

## Sprint 7 — Integration and SDK

**Objective:** Stable library/CLI/SDK for external agents; optional private Reeprov; no IRIS coupling in this repo.  
**Dependencies:** Router plus eval evidence.  
**Deliverables:** Versioned SDK, integration docs, optional adapters.  
**Acceptance:** A third-party-style caller runs a mission without importing private OS code.
