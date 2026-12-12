# Sprint 1 implementation report

**Project:** Virtual Insanity 0.1.0  
**Maturity (evidence-backed):** Bounded LangGraph agent with scripted and local Ollama providers. Not a computer-use agent.  
**Date:** 2026-12-12  
**Branch:** `sprint/01-agent-core`  
**Commit:** none (working tree uncommitted; no push)

## 1. Starting state

| Item | Value |
| --- | --- |
| Repository | `/home/raul-mermans/Desktop/virtual_insanity` |
| Branch at start | `main` at `1526e72` (`origin/main`) |
| Working tree | Clean |
| Sprint 0 | Preserved (`e2443dc`, `1526e72`) |
| Baseline pytest | 48 passed |
| Python | 3.12.16 (uv) |
| Remotes | `origin` https://github.com/RaulMermans/virtual-insanity.git |
| Push/deploy | None |

Work continued on `sprint/01-agent-core`. Unrelated files were not overwritten.

## 2. Changes implemented

- Foundation hardening (deadlines, trace containment, telemetry entry points, policy path, blank env, `.env.example`, LangGraph upgrade, license metadata).
- `ModelProvider.complete` with `ScriptedProvider` and local `OllamaProvider`.
- Agent `StateGraph`: initialize, reason, authorize, execute, observe, verify, recover, finalize.
- Tools: `calculator`, `dataset_lookup`, `text_transform`, `inspect_task_data` (read-only, no eval/exec/shell/fs).
- CLI live path: `--provider` / `--model`; dry-run smoke preserved.
- Tests: 83 passed, 1 skipped (live Ollama unless `--run-live-ollama`).
- Docs, ADR 0011, sprint plan.

## 3. Foundation findings resolved

| Finding | Resolution |
| --- | --- |
| Mission deadlines | Monotonic `deadline_monotonic` + bounded provider/tool timeouts |
| Run id at trace boundary | `RUN_ID_PATTERN` in `LocalJsonlSink` / `MemorySink` |
| Path traversal / symlinks | Resolve + `is_relative_to`; refuse symlink trace files |
| Telemetry at every entry | `apply_external_telemetry_restrictions` in settings, CLI, `run_mission` |
| Unused `policy_path` / duplicate policy | Settings path wired; `policies/default.yaml` is the single source |
| Blank optional env | Empty strings become `None` |
| `.env.example` data dir | `VI_DATA_DIR` not assigned |
| LangGraph versions | Upgraded 0.6.11 → 1.3.3 for CVE-2026-28277; langchain-core 1.9.4. Smoke still passes. |
| License metadata | `pyproject.toml` proprietary pending approval; `LICENSE` still proposed Apache. Owner did not approve. |

## 4. Actual LangGraph architecture

Dry-run: `initialize → smoke → finalize` (unchanged).

Live: `initialize → reason ⇄ authorize → execute → observe → verify → recover → finalize`.

LangGraph is the only orchestrator. The model proposes JSON `{kind, tool_id, arguments}` or `{kind: finish, answer, unsupported}`. Authorization uses registry permissions, not model labels.

## 5. Model and provider configuration

| Provider | Role |
| --- | --- |
| unconfigured | Live runs blocked (`provider_required`) |
| `scripted` | Deterministic tests / evals |
| `ollama` | HTTP `http://127.0.0.1:11434` only |
| cloud names | Disabled unless `VI_ALLOW_CLOUD_INFERENCE`; still not implemented |

Descriptor states: configured / reachable / operational. No silent local→cloud fallback.

Local models inspected (not pulled): `hf-qwen3-0.6b-bf16:50968a4`, `glm-4.7-flash:q4km-hf`, `qwen3-embedding:0.6b`, `qwen3.6:35b`, `qwen3.5:4b`, `qwen3-coder:30b`, `qwen2.5-coder:7b`.

## 6. Tool registry and permission boundaries

All four tools: `programmatic` + `read_only`. Unknown tools, `python.exec`, `shell`, browser/visual, and permission escalation are denied. Write and external side effects remain blocked.

## 7. Deterministic test results

**83 passed, 1 skipped, 0 failed** (`uv run pytest -q`, live marker skipped).

Scripted eval (`evals/cases/agent-scripted.jsonl`): calculator, multi-step invoice, lookup, text extract, unknown shell, unsupported desktop. **These are not intelligence scores.**

## 8. Live model evaluation results

Command: `uv run pytest tests/live --run-live-ollama` — pass.

CLI:

```text
uv run vi-agent run "Calculate 17 times 34" \
  --provider ollama \
  --model hf-qwen3-0.6b-bf16:50968a4 \
  --json
```

Result: `status=succeeded`, `output.answer=578`, ~8s. This is **one** synthetic arithmetic qualification of `hf-qwen3-0.6b-bf16:50968a4`. It is not a claim of general agent competence or computer use.

## 9. Security and privacy evidence

- Gitleaks `--no-git`: no leaks.
- Default traces omit objectives and tool argument strings (agent unit test).
- Path containment tests: invalid run ids and symlink escape rejected.
- External tracing forced off; `LANGGRAPH_STRICT_MSGPACK=true`.
- Live Ollama used localhost only.

## 10. Validation commands and exit codes

| Command | Exit |
| --- | --- |
| `uv sync --locked --group dev` | 0 |
| `uv run ruff check .` | 0 |
| `uv run ruff format --check .` | 0 |
| `uv run mypy src` | 0 |
| `uv run pytest -q` | 0 (83 passed, 1 skipped) |
| `uv run pytest tests/live --run-live-ollama` | 0 |
| `uv run vi-agent --version` | 0 (`0.1.0`) |
| `uv run vi-agent doctor --json` | 0 (`ok: true`) |
| `uv run vi-agent run "Hello World" --dry-run --json` | 0 `dry_run_completed` |
| `uv run vi-agent run "Hello World" --json` | 1 `provider_required` |
| `uv run vi-agent run "Calculate 17 times 34" --provider ollama --model hf-qwen3-0.6b-bf16:50968a4 --json` | 0 `succeeded` / `578` |
| `gitleaks detect --no-git` | 0 |
| `git diff --check` | 0 |
| Hosted GitHub Actions | not run |

## 11. Acceptance criteria

| Criterion | Verdict |
| --- | --- |
| Sprint 0 regressions pass | PASS |
| Foundation findings resolved or documented | PASS |
| Real LangGraph agent graph executes | PASS |
| Provider interface with structured proposals | PASS |
| Safe tools through deterministic authorization | PASS |
| Synthetic multi-step missions | PASS (scripted) |
| Invalid / unauthorized tools blocked | PASS |
| Budgets and deadlines enforced | PASS |
| Recovery bounded | PASS |
| Local traces represent execution | PASS |
| Private data not sent via telemetry | PASS |
| Local model qualification recorded | PASS (`hf-qwen3-0.6b-bf16:50968a4` calculator) |
| Lint / types / tests | PASS |
| Docs distinguish implemented / tested / planned | PASS |
| Computer-use agent | NOT APPLICABLE (explicitly not claimed) |
| License published as Apache 2.0 | NOT APPLICABLE (pending owner) |
| Push / publish | NOT APPLICABLE |

## 12. Remaining limitations

No browser/visual/computer use. No cloud inference. No durable checkpoints. No Reeprov/IRIS/HALO/GAIA/OSWorld. License unapproved. Hosted CI not re-proven on this branch. Live qualification is one small model on one arithmetic task.

## 13. Git status and commit information

- **Branch:** `sprint/01-agent-core` (from `main` `1526e72`)
- **HEAD:** still `1526e72` (Sprint 1 uncommitted)
- **Remote operations:** none
- **Diff:** modified Sprint 0 files plus new agent/provider/tool/test/doc paths (see `git status`)

## 14. Recommended Sprint 2 scope

Programmatic execution: more allowlisted tools, sandbox policy, still no browser/desktop. Keep LangGraph, budgets, and no cloud fallback.

Do not start Sprint 2 in this report.
