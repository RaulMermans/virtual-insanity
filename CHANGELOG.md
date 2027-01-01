# Changelog

## 0.6.0a1 — Sprint 7 (Restricted Experimental SDK)

- Thin synchronous public Python SDK (`VirtualInsanity`, `SDKMissionResult`, `CapabilityReport`, `RunTelemetry`, `ArtifactContent`) exported from `virtual_insanity` with zero import side effects.
- Runtime-enforced capability profiles (`restricted-preview` default, `experimental-visual` explicit opt-in) enforced at both mission intake and `ExecutionPolicy` intersection; blocks `desktop_transfer`, mixed visual+programmatic workflows, research/open-internet retrieval, autonomous evaluator recovery, `python_execute`, and external side effects.
- Workspace-bounded `artifacts()` / `read_artifact()` with SHA-256 verification and symlink/traversal rejection.
- Read-only privacy-safe `telemetry()` backed by redacted local JSONL traces (`trace:<run_id>`).
- CLI `--profile` option on `vi-agent run` sharing the exact same profile enforcement path.
- 8 public-SDK integration examples (`examples/sdk_01_*.py`–`examples/sdk_08_*.py`), `docs/SDK.md`, ADR 0014, and versioned live SDK qualification results (`evals/results/sprint-07-sdk-qualification.json`).
- Historical evaluation JSON artifacts remain unchanged.

## Unreleased

- Sprint 12.1: every live turn must be one typed action that fits a closed schema, and an ending cannot contradict its own report. Earlier actions are shown in the same form, which stopped the model from finishing halfway. `ActorQualification` is the only way for a model to use the isolated driver; none ships. `PortalHostDriver` (experimental, scripts only) shares one window through the GNOME portals. The isolated driver can use open menus. Campaigns resume after an interruption and can run through HALO. `qwen3.6:35b` failed the fourth held-out set on its final claims and stays unqualified.
- Sprint 12: `IsolatedHostDriver` reads windows from the display server and controls from the accessibility service instead of from a cooperating test app, masks only the excluded window, and detects takeover. It is refused for any provider that is not scripted. Gates 3 and 5 accept `--driver isolated`. A cancel now drops the running model request. After an action without effect the live session accepts only the fixed schema, and it questions a success claim when nothing was attempted. Live sessions offer no readers for absent file types. `HaloProvider` keeps to HALO's input and schema limits and was used live for the first time. `qwen3.6:35b` failed a third, new held-out set and stays unqualified. ADR 0017 records a contained trial of the Wayland portals.
- Sprint 11.1: the runtime owns live completion through an optional screen check (`expect_screen`), ends a session that keeps proposing a twice-declined action, and retries unreadable replies with a fixed schema. Added `HaloProvider` (explicit, no fallback, not yet used live), `IsolatedHostDriver` for scripted tests, a thinking switch, and a new held-out set. `qwen3.6:35b` passed the held-out set once but is not reliably qualified.
- Sprint 11: first qualification runs on the EVO X3. The live session now questions a success claim after an action without effect, stops asking about an action declined twice, and asks again after an unreadable reply. Added held-out cases, a capability manifest, a combined report, and reviewed lessons. No actor model passed Gate 2.
- Sprint 10.1: the host desktop actuator refuses a target that changed since the model saw the screen (`stale_element`). Added the EVO X3 qualification campaign (`evals/run_hardware_campaign.py`), ADR 0017, the operating model, and assessments of NVIDIA NOCA, FlashCUA, and local models. CI now installs Chromium, so browser security tests run there instead of being skipped. No live-model or hardware results.
- Sprint 10: live sessions are reachable through `VirtualInsanity.create_live_session`, `vi-agent live`, and an authenticated loopback bridge (`LiveBridge`, `vi-agent live-serve`). `dry_run` is the default in all three. Added `examples/sdk_09_live_session.py`, a scripted live-session eval suite, and ADR 0016; `make live-smoke` now runs over the bridge. Existing missions, commands, and examples are unchanged. No live-model or real-desktop results yet.
- License: released under Apache 2.0 with the owner's approval on 24 December 2026. Added `NOTICE`.
- Sprint 9: offline foundation for an interactive agent: browser attachment modes, autonomy modes with single-use approvals, `LiveSession` with a zero-model fast path, a host desktop driver contract with `FakeHostDriver`, and `make live-smoke`. Not exposed by the SDK or CLI. No native host driver and no live-model results yet. New policy fields default to the previous behavior, except that password-manager apps are excluded.
- Sprint 5: opt-in isolated visual desktop on the existing LangGraph agent (`desktop_*` tools, visual-only profile). Host desktop control is not implemented. Historical eval JSON is unchanged.

- Sprint 4.2 closure: Hub GAIA attachments after terms acceptance, ffmpeg PCM transcription, submit-only independent hash/identity, dirty-tree Space refuse. Historical eval JSON is unchanged.
- Sprint 4.2: authorized GAIA Hub attachment fallback, loopback vision/audio tools, submission preview hash. Historical eval JSON is unchanged.
- Sprint 4: opt-in Research Gateway, qualified ReAct profile, GAIA course adapter (no auto-submit), git-archive HF staging, Space shell. Historical eval JSON is unchanged.
- Sprint 3.2: optional LangGraph `plan_execute` strategy, evidence-backed subgoals, bounded progress recovery, trajectory conversation packing. Frozen Config C browser suite 8/11. Sprint 3 and 3.1 result files are unchanged.
- Sprint 3.1: browser-aware context packing, identity-based element refs, explicit fixture home snapshot, no silent download substitution, versioned graders `competence-v1-r4`. Sprint 3 5/11 JSON is unchanged.

## 0.3.0 — Sprint 3

- Native finish requires `disposition`; free-form assistant content is not treated as a successful finish.
- Trusted capability manifest distinguishes available, enabled, and authorized modalities.
- Browser tools run inside the existing LangGraph loop when `--enable-browser` and a synthetic fixture root are set.
- Default missions remain programmatic-only.

## 0.2.2 — Sprint 2.2 closure notes

- Public brand lockup and emblem in `docs/assets/`, shown on the README.
- Sprint 2.2 closure: optional output schema, format-only rewrite, grader `competence-v1-r3` metric split.

## 0.2.2 — Sprint 2.2

- Model-facing tool schemas keep nested properties, enums, and constraints from canonical contracts.
- Validation errors name the invalid field and expected structure; arguments are not auto-repaired.
- Explicit action protocols: `json_v1` (Sprint 2.1 JSON), `json_v2` (complete schemas), `ollama_tools` (native calls translated into action contracts).
- Model context includes prior arguments, tool results, and actionable error detail.
- Optional experimental working state, off by default.
- Independent graders version `competence-v1-r2` (named financial artifact fields; separate answer/evidence/formatting).
- Benchmark runner records protocol, sampling, trajectory metrics; opt-in local diagnostics are gitignored.
- Sprint 2.1 benchmark JSON files are unchanged.

## 0.2.1 — Sprint 2.1

- Verification requires a trusted oracle (acceptance or registered grader). Observation substring match and artifact checksums no longer imply `verified`.
- Exports never overwrite; destination symlinks and flattened collisions are rejected; nested artifact paths are preserved.
- Mission deadline is taken before workspace preparation. Mutating/expensive tools run in killable processes; workspaces refuse writes after close.
- Model context keeps scalars, ids, aggregations, and error classes under a size bound. Full observations stay private.
- Tools exposed to the model are filtered by policy, workspace presence, and write permission. Authorization still runs on every action.
- Competence v1 dataset, held-out financial fixture, independent graders, and `evals/run_benchmark.py`.
- `python_execute`, browser, and visual modalities remain unavailable.

## 0.2.0 — Sprint 2

- Per-mission workspace with manifests, path/symlink/size limits, and explicit workspace writes.
- Programmatic tools: workspace_list, file_read, pdf_extract, csv_inspect, csv_query, json_query, artifact_write.
- Verification statuses: succeeded only with independent evidence.
- Deadline taken at mission intake and not reset; tool timeouts no longer block on executor shutdown.
- Ollama: loopback only, no proxy, no redirects, tool schemas, structured format, unknown token usage is not treated as zero.
- Packaged default policy for wheel installs; `VI_POLICY_PATH` honored at CLI and `run_mission`.
- `python_execute` blocked (no validated isolation boundary).
- PDF extraction via pypdf (BSD), not PyMuPDF.
- License metadata remains proprietary pending owner approval.

## 0.1.0 — Sprint 1

- Bounded LangGraph agent graph with authorize-before-execute.
- Scripted provider for deterministic tests; local Ollama provider (no cloud fallback).
- Read-only tools: calculator, dataset_lookup, text_transform, inspect_task_data.
- Foundation hardening: monotonic deadlines, trace path containment, telemetry at every entry, policy path wiring, blank env normalization.
- LangGraph upgraded to 1.3.3 (CVE-2026-28277 / GHSA-g48c-2wqr-h844).
- License metadata remains proprietary pending owner approval.

## 0.0.1 — Sprint 0

- Package `virtual-insanity` with CLI `vi-agent`.
- Typed mission contracts and fail-closed execution policy.
- Compiled LangGraph dry-run smoke graph.
- Local JSONL traces and doctor checks.
- Documentation, ADRs, tests, and CI workflow.

License text is proposed Apache 2.0 pending owner approval.
