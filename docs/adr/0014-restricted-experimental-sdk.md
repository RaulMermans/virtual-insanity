# ADR 0014: Restricted Experimental Public Python SDK Boundary

- **Status:** Accepted
- **Date:** 2026-12-18
- **Sprint:** Sprint 7

## Context

Sprint 6.3 (`SPRINT_06_3_RESTRICTED_CAPABILITY_QUALIFIED`) established that Virtual Insanity's deterministic core, authorization boundary, runtime-owned completion authority, programmatic tools, fixture browser, browser+programmatic hybrids, and isolated single-step desktop interactions are reliable and independently verified, while complex multi-step desktop artifact round-trips and unqualified visual+programmatic workflows remain limited by local 30B/7B model competence.

Independent applications (such as future external consumers) need a stable, typed, locally installable Python interface to submit missions, inspect results, retrieve artifacts, and read privacy-safe telemetry without importing private runtime internals or widening execution authority.

## Decision

1. **Single engine, thin facade:** Expose `VirtualInsanity` under `virtual_insanity` as a thin synchronous facade directly over `run_mission`, `ExecutionPolicy`, `CapabilityManifest`, `Workspace`, and `LocalJsonlSink`. No second orchestrator, HTTP server, or MCP layer is added.
2. **Runtime-enforced capability profiles:** Introduce canonical profiles (`restricted-preview` default, `experimental-visual` explicit opt-in) enforced at both mission intake (`validate_request_for_profile`) and policy intersection (`intersect_policy_with_profile`). Callers cannot bypass profile restrictions via request flags, policy overrides, or environment variables.
3. **Explicitly isolated disabled capabilities:** `desktop_transfer` (multi-step desktop artifact round-trip), mixed visual+programmatic workflows, research/open-internet retrieval, autonomous evaluator recovery, `python_execute`, and external side effects remain disabled in both public SDK profiles while internal development/evaluation entry points remain intact.
4. **Zero import side effects:** Importing `virtual_insanity` or instantiating `VirtualInsanity` must not start browsers, Docker containers, or model services.
5. **CLI/SDK parity:** `vi-agent run --profile <name>` uses the same profile enforcement functions as `VirtualInsanity`.
6. **Privacy-preserving consumer telemetry:** Expose read-only trace summaries derived exclusively from `TraceEvent.sanitized_dump()` under `LocalJsonlSink` path containment.
7. **Workspace-bounded artifact retrieval:** Expose `artifacts()` and `read_artifact()` enforcing symlink rejection, workspace containment, artifact-kind filtering, and SHA-256 integrity checks.

## Consequences

- External Python applications can integrate cleanly with `virtual_insanity` (`0.6.0a1`) using typed contracts and explicit recovery guidance without depending on internal modules.
- Unqualified capabilities cannot silently leak into the public SDK surface.
- Full-engine competence claims remain explicitly separate from restricted SDK qualification.
