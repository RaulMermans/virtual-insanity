# Sprint 7 Plan — Restricted Experimental SDK & Developer Integration

**Branch:** `sprint/07-experimental-sdk` (from `sprint/06.3-final-qualification` at `ad43623`)  
**Baseline Status:** `SPRINT_06_3_RESTRICTED_CAPABILITY_QUALIFIED`  
**Owner Approval:** Confirmed prior to implementation (`0.6.0a1`, `restricted-preview` + `experimental-visual`).

## Objective

Expose Virtual Insanity's qualified execution core as a thin, locally installable Python SDK (`virtual-insanity` `0.6.0a1`) with runtime-enforced capability profiles, structured consumer contracts, workspace-bounded artifact access, read-only privacy-safe telemetry, and CLI parity—without introducing a second execution engine or widening capability claims.

## Workstreams

1. **Runtime-enforced SDK capability profiles (`src/virtual_insanity/sdk/profiles.py`)**
   - `restricted-preview` (default): programmatic tools, explicit-opt-in workspace artifact I/O, controlled fixture browser, and browser+programmatic hybrid workflows.
   - `experimental-visual` (explicit opt-in): isolated Docker desktop observation and bounded single-step/exact-once graphical interactions; requires explicit allowlisted visual target.
   - Disabled in both restricted profiles: `desktop_transfer` (multi-step desktop artifact round-trip), unqualified visual+programmatic workflows, research/open-internet retrieval, autonomous runtime evaluator recovery, arbitrary shell/code/host-FS access, and external side effects.
   - Enforced at both mission intake and policy intersection (`ExecutionPolicy`). Conflicting flags cannot bypass profile restrictions.

2. **Read-only consumer telemetry (`src/virtual_insanity/sdk/telemetry.py`)**
   - Read and summarize local redacted JSONL trace files through `LocalJsonlSink` path containment.
   - Expose modalities, tool calls, authorization denials, failure categories, verification outcomes, latency/token usage, and artifact IDs without exposing raw prompts, screenshots, credentials, or tool arguments.

3. **Thin public SDK facade (`src/virtual_insanity/sdk/client.py` and `src/virtual_insanity/__init__.py`)**
   - Synchronous `VirtualInsanity` client wrapping `run_mission`, `ExecutionPolicy`, `CapabilityManifest`, `Workspace`, and `LocalJsonlSink`.
   - Zero execution side effects on import or client construction.
   - Expose `capabilities()`, `validate()`, `run()`, `artifacts()`, `read_artifact()`, `telemetry()`, and `list_runs()`.
   - Return structured `SDKMissionResult` with completion authority, verification status, recovery guidance, resource usage, executed modalities, evidence refs, and redacted trace ref.

4. **CLI parity & packaging (`src/virtual_insanity/cli.py`, `pyproject.toml`)**
   - Add `--profile` to `vi-agent run` using the exact same profile validation and policy intersection path.
   - Bump package version to `0.6.0a1`; preserve existing license; build and test local wheel installation.

5. **Integration examples (`examples/sdk_*.py`)**
   - 8 runnable public-SDK examples: CSV analysis, workspace artifact creation, controlled browser extraction, browser-to-programmatic analysis, opted-in bounded desktop interaction, trusted runtime verification, unsupported mission rejection, and failed mission consumption.

6. **Testing, live qualification, and documentation**
   - Deterministic SDK unit, security, profile-bypass, artifact provenance, trace privacy, CLI parity, and wheel-install tests.
   - Live local qualification (programmatic 3/3, fixture browser 2/2, browser+programmatic 2/2, financial regression, browser regression, negative/bypass 100%, experimental visual exact-once typing, 100% worker cleanup).
   - Update `docs/SDK.md`, `README.md`, `docs/STATUS.md`, `docs/ROADMAP.md`, `CHANGELOG.md`, and write `docs/sprints/sprint-07-implementation-report.md`.
