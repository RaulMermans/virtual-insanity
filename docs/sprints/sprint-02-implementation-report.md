# Sprint 2 implementation report

**Project:** Virtual Insanity 0.2.0  
**Maturity (evidence-backed):** Bounded LangGraph programmatic agent with isolated workspaces. Not a computer-use agent. Sandboxed Python execution is not implemented.  
**Date:** 2026-12-12  
**Branch:** `sprint/02-programmatic-execution`  
**HEAD:** `5af02eb` plus uncommitted Sprint 2 work (no push)

## 1. Starting repository state

| Item | Value |
| --- | --- |
| Repository | `/home/raul-mermans/Desktop/virtual_insanity` |
| Branch at start | `main` at `5af02eb` (`origin/main`, clean) |
| Sprint 1 | Preserved in `583bdb2` / `sprint/01-agent-core` |
| Baseline pytest | 83 passed, 1 skipped (`uv run pytest -q`) |
| Remotes | `origin` https://github.com/RaulMermans/virtual-insanity.git |
| Push/deploy | None |

Created `sprint/02-programmatic-execution` from `main`. Uncommitted Sprint 1 work was not present; working tree was clean.

## 2. Sprint 1 findings resolved

| Finding | Resolution |
| --- | --- |
| Verify treated nonempty answers as success | `verify_finish` requires tool/artifact evidence. `succeeded` only with `verification_status=verified`. Unsupported / unverifiable labeled. |
| Deadline reset in initialize | Intake `deadline_monotonic` is preserved. |
| ThreadPoolExecutor timeout blocked on shutdown | `shutdown(wait=False, cancel_futures=True)`. No claim of thread kill. Wall-clock test. |
| Incomplete tool schemas / missing usage as zero | Compact tool cards + Ollama JSON format schema. `usage_known=false` when counts missing. |
| Repeated `/api/tags` | Descriptor cached 30s. |
| Ollama transport | Loopback only, empty ProxyHandler, redirects refused. |
| Policy path | `VI_POLICY_PATH` via settings for CLI and `run_mission`. |
| Authorize ignored arguments | Schema validated before execute. Writes need policy + mission opt-in. |
| Trace symlink after resolve | `lstat` before resolve; `O_NOFOLLOW` append. Canonical tool/error ids. Secret-like redaction test. |
| Wheel policy missing | `virtual_insanity/resources/default.yaml` installed; wheel test. |
| License | Still proprietary pending owner approval. |

## 3. Implemented capabilities

Workspace isolation, file/CSV/JSON/PDF tools, artifact writes, independent verification, CLI `--input`/`--output-dir`/`--max-tokens`, doctor workspace + sandbox probe, 25 programmatic eval cases, financial fixtures.

## 4. Current LangGraph architecture

Dry-run: `initialize → smoke → finalize`.

Live: workspace init → `initialize → reason ⇄ authorize → execute → observe → verify → recover → finalize`.

LangGraph remains the only orchestrator.

## 5. Workspace and permission boundaries

`$VI_DATA_DIR/workspaces/<run_id>/{inputs,tmp,artifacts,meta}`. Inputs copied read-only with `O_NOFOLLOW`. Model sees file ids. `--output-dir` opts into workspace write and exports artifacts. Home/root export rejected. `python_execute` not registered.

## 6. Programmatic tool registry

`calculator`, `dataset_lookup`, `text_transform`, `inspect_task_data`, `workspace_list`, `file_read`, `pdf_extract`, `csv_inspect`, `csv_query`, `json_query`, `artifact_write`.

PDF via **pypdf** (BSD), not PyMuPDF (AGPL).

## 7. Sandbox readiness and evidence

```text
{'python_execute': 'blocked', 'runtime': 'docker', 'available': True, 'isolated': False,
 'reason': 'docker is present but python_execute is blocked until an approved non-root,
 no-network worker image and isolation tests exist'}
```

Docker daemon is reachable. No image pull, no worker, no isolation tests. **BLOCKED.**

## 8. Deterministic test results

`uv run pytest -q` → **102 passed, 1 skipped, 0 failed** (103 collected; live marker skipped).

`uv run python evals/run_programmatic.py` → **failed: 0** (25 task-level cases, including scripted financial analysis). Scripted success is not intelligence.

Wheel: `tests/integration/test_wheel_install.py` passed (default policy present in installed wheel).

## 9. Live model qualification results

Local models inspected, not pulled: `hf-qwen3-0.6b-bf16:50968a4`, `qwen3.5:4b`, `qwen2.5-coder:7b`, `qwen3-coder:30b`, `qwen3.6:35b`, `glm-4.7-flash:q4km-hf`, `qwen3-embedding:0.6b`.

Subset run: `uv run python evals/qualify.py hf-qwen3-0.6b-bf16:50968a4 qwen3.5:4b`

| Model | Mission | Status | Verified | Competent |
| --- | --- | --- | --- | --- |
| hf-qwen3-0.6b-bf16:50968a4 (digest `567795ad…`) | calc-17-34 | completed / unverifiable | no | **no** (answered 578 without tool evidence) |
| hf-qwen3-0.6b-bf16:50968a4 | lookup-oslo | completed / unverifiable | no | **no** |
| qwen3.5:4b | calc-17-34 | failed / stalled_actions | no | **no** |
| qwen3.5:4b | lookup-oslo | succeeded / verified | yes | yes (this task only) |

`uv run pytest tests/live --run-live-ollama` → pass. 0.6B calculator is **not** reported as a competence pass under Sprint 2 verification rules.

Larger coder/35B models were not run (budget).

## 10. Demonstration mission outcome

Scripted path (`financial-analysis` in programmatic.jsonl): **PASS** (runtime). Expected fixture: 2023=350, 2024=445, YoY≈27.14%, strongest segment Software.

Live `qwen3.5:4b` CLI (inputs: sales.csv + two PDFs + notes.json, `--output-dir`, 180s, 12 steps): **FAIL** `stalled_actions` after 2 steps, no artifacts. Earlier attempt: `budget_exceeded` before tool cards were compacted.

0.6B was not used for the full financial mission after it failed independent verification on simpler tasks.

## 11. Artifact verification evidence

Runtime checks artifact path, size, and sha256 against the workspace file, not the model claim. Scripted artifact-write and financial cases reach `verification_status=verified`. Live demo produced no artifacts.

## 12. Privacy and security evidence

- Gitleaks `--no-git`: no leaks.
- Secret-like strings in permitted trace fields redacted.
- Document prompt-injection cannot enable `shell`.
- Symlink inputs and artifact traversal rejected.
- Default traces omit objectives, arguments, outputs, personal paths.

## 13. Acceptance criteria

| Criterion | Verdict |
| --- | --- |
| Sprint 1 regressions preserved | PASS (102 passed includes prior suite) |
| Hardening findings resolved or blocked | PASS |
| Per-mission workspace | PASS |
| Safe typed programmatic tools | PASS |
| Workspace-scoped artifacts | PASS (scripted) |
| Independently verifiable artifacts | PASS (runtime + eval) |
| Deterministic permission enforcement | PASS |
| Deadlines and resource bounds | PASS |
| Privacy-preserving traces | PASS |
| Reproducible programmatic evals | PASS |
| Local model qualification evidence | PASS (recorded; competence limited) |
| Honest sandbox readiness | PASS (BLOCKED python_execute) |
| Financial demo | FAIL live / PASS scripted |
| Engineering validation | PASS (local gates; hosted CI not run) |
| Full computer-use agent | NOT APPLICABLE |
| Sandboxed code execution | BLOCKED |

## 14. Known limitations

No browser/visual/computer use. No `python_execute`. Small models often skip tools or stall. Default CLI timeout is still 30s for non-demo runs. License unapproved. Hosted CI not run. Token usage from Ollama is used only when both counts are present.

## 15. Git state

- **Branch:** `sprint/02-programmatic-execution` (from `main` `5af02eb`)
- **Remote operations:** none
- **Working tree:** Sprint 2 files uncommitted (owner did not request a commit)

## 16. Recommended Sprint 3 scope

Do not start Sprint 3 in this report. When authorized: Playwright browser modality using the same authorize-before-execute graph, still no visual desktop control, still no fake Python sandbox unless an approved worker image and kill-on-timeout tests exist.
