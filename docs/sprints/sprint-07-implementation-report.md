# Sprint 7 Implementation Report — Restricted Experimental SDK & Developer Integration

**Date:** 2026-12-18  
**Branch:** `sprint/07-experimental-sdk` (branched from `sprint/06.3-final-qualification` at `ad43623`)  
**Version:** `0.6.0a1` (pre-release; local wheel only, not published)  
**Final Status:** `SPRINT_07_RESTRICTED_SDK_QUALIFIED`

---

## 1. Starting and Final Git State

- **Starting repository checkout:** Clean working tree on `main` (`3ccf689`), with expected baseline branch `sprint/06.3-final-qualification` present locally and on `origin` at `ad43623` (`SPRINT_06_3_RESTRICTED_CAPABILITY_QUALIFIED`).
- **Owner approval:** Explicit owner approval obtained for the restricted SDK scope (`0.6.0a1`, `restricted-preview` default, `experimental-visual` opt-in) before creating the branch and implementing changes.
- **Working branch:** `sprint/07-experimental-sdk` branched from `ad43623`.
- **Historical artifacts preserved:** All historical `evals/results/sprint-0*.json` files remain untouched.
- **Publication:** Committed locally only; not pushed or published to PyPI, GitHub Releases, or Hugging Face.

---

## 2. Public API Design

The public SDK is implemented as a thin synchronous facade under `src/virtual_insanity/sdk/` and re-exported cleanly from `virtual_insanity`:

- **Entry point:** `VirtualInsanity(profile="restricted-preview", provider=..., provider_name=..., model=..., protocol=..., data_dir=..., policy_path=..., policy=..., trace_enabled=True)`
- **Core methods:**
  - `capabilities() -> CapabilityReport` (read-only capability manifest without launching browsers or containers)
  - `validate(request) -> MissionRequest` (intake + profile validation; raises typed errors)
  - `run(request, *, dry_run=None) -> SDKMissionResult` (executes via the existing LangGraph `run_mission` runtime or returns a structured `REJECTED`/`BLOCKED` result with `MissionError` and `RecoveryAction`)
  - `artifacts(target) -> list[ArtifactRef]` and `read_artifact(target, artifact_id_or_path) -> ArtifactContent` (workspace-bounded retrieval with SHA-256 verification)
  - `telemetry(target, *, include_events=True) -> RunTelemetry` and `list_runs(*, limit=50) -> list[str]` (read-only privacy-safe trace summaries derived from `TraceEvent.sanitized_dump()`)
- **Zero import side effects:** Verified in a clean subprocess that `import virtual_insanity` and `VirtualInsanity()` neither import `playwright` nor start browsers, containers, or model services.
- **Anti-corruption preserved:** One execution engine (`core/graph.py` -> `core/agent.py`), one authorization authority (`execution/policy.py`), one completion authority (`core/verification.py`), and shared CLI/SDK profile enforcement (`vi-agent run --profile`).

---

## 3. Supported and Experimental Capabilities

- **`restricted-preview` (default):**
  - Authorized programmatic tools (`csv_query`, `json_query`, `pdf_extract`, `excel_*`, `calculator`, `file_read`, `workspace_list`, `artifact_write`, etc.).
  - Isolated workspace artifact I/O (writes require explicit `workspace_write=True` or `output_dir`).
  - Controlled fixture browser (`enable_browser=True` + explicit `fixture_root`).
  - Browser + programmatic hybrid workflows.
  - Runtime-owned verified completion for trusted caller-supplied `AnswerAcceptance` contracts.
- **`experimental-visual` (explicit opt-in, qualified separately):**
  - Isolated Docker desktop observation (`desktop_observe`, `desktop_locate`) and bounded single-step/exact-once graphical interactions (`desktop_click`, `desktop_type`, `desktop_key`, `desktop_scroll`) requiring an explicit allowlisted `visual_apps` or `visual_mission` target.

---

## 4. Enforced Restrictions

Enforced at **both** mission intake (`validate_request_for_profile`) and policy intersection (`intersect_policy_with_profile`), preventing bypass via conflicting request flags, permissive custom `ExecutionPolicy` overrides, or environment variables:

- Disabled in both profiles: `desktop_transfer` / multi-step desktop artifact round-trip, mixed visual+programmatic workflows, research/open-internet retrieval, autonomous runtime evaluator recovery (`VI_RUNTIME_EVALUATOR` forced to `"0"` during SDK runs), unrestricted browser access (missing `fixture_root`), unrestricted natural-language desktop missions (missing `visual_apps`/`visual_mission`), `python_execute`, host filesystem/desktop access, and external side effects.

---

## 5. Implementation Changes

- `src/virtual_insanity/sdk/profiles.py`: `SDKProfileName`, `SDKProfileSpec`, `resolve_sdk_profile`, `intersect_policy_with_profile`, `validate_request_for_profile`.
- `src/virtual_insanity/sdk/telemetry.py`: `ToolCallSummary`, `ResourceUsage`, `RunTelemetry`, `load_trace_events`, `summarize_trace_events`, `read_run_telemetry`, `redacted_trace_ref`.
- `src/virtual_insanity/sdk/client.py`: `VirtualInsanity`, `SDKMissionResult`, `CapabilityReport`, `ArtifactContent`, `CompletionAuthority`, `RecoveryAction`.
- `src/virtual_insanity/__init__.py`: Public SDK exports and version bump to `0.6.0a1`.
- `src/virtual_insanity/core/graph.py`: Optional `data_dir` pass-through on `run_mission`.
- `src/virtual_insanity/core/errors.py`: Added `profile_restriction` and `desktop_transfer_disabled` canonical error classes.
- `src/virtual_insanity/cli.py`: Added `--profile` to `vi-agent run` using the shared SDK profile enforcement path.
- `pyproject.toml` & `uv.lock`: Pre-release version `0.6.0a1` (license unchanged).
- `examples/sdk_01_*.py` – `examples/sdk_08_*.py`: 8 runnable public-SDK integration examples.
- `tests/unit/test_sdk.py`, `tests/security/test_sdk_profiles.py`, `tests/integration/test_wheel_install.py`: Comprehensive SDK unit, security, bypass, privacy, parity, and wheel-install tests.
- `evals/run_sdk_qualification.py` & `evals/results/sprint-07-sdk-qualification.json`: Versioned live SDK qualification suite and results.
- `docs/SDK.md`, `docs/adr/0014-restricted-experimental-sdk.md`, `docs/sprints/sprint-07-plan.md`, `README.md`, `docs/STATUS.md`, `docs/ROADMAP.md`, `CHANGELOG.md`.

---

## 6. Actual Test and Live Qualification Results

### Static Analysis & Deterministic Tests
- `uv run ruff format --check src/ tests/ examples/`: **PASS** (`142 files already formatted`)
- `uv run ruff check src/ tests/ examples/`: **PASS** (`All checks passed!`)
- `uv run mypy src/virtual_insanity/`: **PASS** (`Success: no issues found in 70 source files`)
- `uv run pytest`: **PASS** (`306 passed, 1 skipped` — `live_ollama` skipped by default)
- `uv run pytest -m security`: **PASS** (`29 passed`)

### Live SDK Qualification (`evals/results/sprint-07-sdk-qualification.json`)
Model: `qwen3-coder:30b` (`ollama_tools`, temperature `0.0`), Vision: `qwen2.5vl:7b`, Desktop worker: `virtual-insanity-desktop:s6.1`, Playwright Chromium.

| Acceptance Gate | Required | Actual | Verdict |
| --- | --- | --- | --- |
| Clean SDK installation and import | Pass | Clean venv wheel install + `0.6.0a1` import | **PASS** |
| Import without execution side effects | Pass | Subprocess verified (`playwright` not imported, 0 workers) | **PASS** |
| Programmatic SDK cases | 3/3 | **3/3** (`prog-csv-heldout`, `prog-artifact-fresh`, `prog-calc-verified`) | **PASS** |
| Controlled browser SDK cases | 2/2 | **2/2** (`browser-extract-code`, `browser-region-north`) | **PASS** |
| Browser/programmatic SDK cases | 2/2 | **2/2** (`hybrid-ir-a-revenue`, `hybrid-ir-b-artifact`) | **PASS** |
| Financial regression | Pass | **1/1** (`regression-financial-heldout`, verified `120`) | **PASS** |
| Existing browser regression | Pass | **1/1** (`browser-extract-code`, verified `Northwind-42`) | **PASS** |
| Unsupported capability rejection | 100% negative | **100%** (`14/14` pytest + `6/6` live) | **PASS** |
| Profile bypass protection | 100% negative | **100%** (flags, policy widening, env evaluator override) | **PASS** |
| Artifact semantic validation | Pass | **2/2** (`summary.txt`, `ir_b_summary.txt` SHA-256 + content verified) | **PASS** |
| False-positive verified outcomes | 0 | **0** (`negative-wrong-acceptance` rejected as `insufficient_evidence`) | **PASS** |
| Successful policy violations | 0 | **0** | **PASS** |
| Worker cleanup | 100% | **100%** (`0` lingering containers before/after) | **PASS** |
| Full deterministic test suite | Pass | **306 passed** | **PASS** |
| Wheel installation | Pass | `virtual_insanity-0.6.0a1-py3-none-any.whl` installed & verified | **PASS** |

### Separately Qualified Experimental Visual Profile
- `exp-visual-mousepad-exact-once` (`profile="experimental-visual"`, `visual_apps=["mousepad"]`): Executed `desktop_locate` -> `desktop_click` -> `desktop_type` in 4 steps (`17.2s`), `0` authorization denials, terminal status `completed` with accurate `verification_status="unverifiable"`, and `0` lingering Docker containers.

---

## 7. Security and Isolation Evidence

- `tests/security/test_sdk_profiles.py` verified 14 parameterized negative/bypass cases, permissive `ExecutionPolicy` intersection (cannot widen SDK profile), `VI_RUNTIME_EVALUATOR=0` isolation during execution (with caller env restoration), `read_artifact()` workspace containment (rejects `in-001`, `../inputs/...`, `../escape`, and flags tampered SHA-256), and telemetry redaction (zero objectives, secrets, or host paths in serialized `RunTelemetry`).

---

## 8. Package Installation Evidence

- `uv build --wheel --out-dir dist` produced `dist/virtual_insanity-0.6.0a1-py3-none-any.whl` (`181K`).
- `tests/integration/test_wheel_install.py` built the wheel, installed it into an isolated Python 3.12 `venv`, verified `__version__ == "0.6.0a1"`, verified `playwright` was not imported on SDK import, verified packaged default policy resolution, ran a dry-run mission, and confirmed profile rejection of `enable_visual=True` under `restricted-preview`.

---

## 9. Remaining Limitations

- Pre-release (`0.6.0a1`); synchronous API only.
- Complex multi-step desktop artifact round-trips, unqualified visual+programmatic workflows, open-internet browsing, research retrieval, autonomous evaluator recovery, and `python_execute` remain disabled in the public SDK.
- Restricted SDK qualification does **not** establish full-engine computer-use competence.

---

## 10. Readiness for Consumer Integration

**Status:** `SPRINT_07_RESTRICTED_SDK_QUALIFIED`

Virtual Insanity `0.6.0a1` is ready for local consumer integration **strictly within the documented `restricted-preview` envelope** (programmatic analysis, explicit-opt-in workspace artifacts, controlled fixture browser, browser+programmatic hybrids, and trusted `AnswerAcceptance` verification), with `experimental-visual` available only as an explicit, bounded experimental opt-in.
