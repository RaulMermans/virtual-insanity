# Sprint 0 implementation report

**Project:** Virtual Insanity 0.0.1  
**Maturity (evidence-backed):** Project foundations established; deterministic runtime smoke path validated.  
**Date:** 2026-12-12  
**Branch:** `sprint/00-project-foundations`  
**Commit:** none (working tree uncommitted; no remote operations)

## 1. Starting state

| Item | Value |
| --- | --- |
| Repository location | `/home/raul-mermans/Desktop/virtual_insanity` |
| Initial contents | Empty directory (only `.` / `..`) |
| Git | Not a repository; initialized `main`, then `sprint/00-project-foundations` |
| Initial commit | None |
| Working tree | Clean empty tree before scaffolding |
| Python | 3.12.16 |
| uv | 0.13.7 |
| gitleaks | 8.30.1 |
| Conflicts | Folder name uses underscore (`virtual_insanity`); package/repo name uses hyphen (`virtual-insanity`). Adjacent Desktop projects (`IRIS`, `Reeprov-sprint-19`, `halo-control`) were not accessed. |

The directory was dedicated and empty. No unrelated files were overwritten.

## 2. Implemented changes

- **Packaging:** `pyproject.toml`, `uv.lock`, Hatchling, CLI entry `vi-agent`.
- **Contracts:** Pydantic `MissionRequest`/`MissionResult`/`ActionRequest`/`ActionResult`; generated run IDs; budget and metadata allowlists.
- **LangGraph:** Compiled `StateGraph` with `initialize` → `smoke` → `finalize`. No LLM, network, browser, or arbitrary code.
- **Policy:** YAML + embedded fail-closed defaults; live runs blocked.
- **Config:** `VI_*` settings, platform data dir, LangSmith/LangChain tracing forced off.
- **Observability:** Versioned trace events and local JSONL sink (`0600` files, `0700` dirs where supported). Failures raise.
- **CLI:** `--help`, `--version`, `doctor`, `run --dry-run`.
- **Tests:** 48 behavioral tests (unit, integration, security).
- **Docs:** README, AGENTS.md, CLAUDE.md, vision/architecture/roadmap/status, 10 ADRs, security, evals, integrations, runbooks.
- **Tooling:** Makefile, Ruff, Mypy, pre-commit config (hooks not installed globally), GitHub Actions workflow (not executed on GitHub).

## 3. Repository structure

```text
virtual_insanity/
├── README.md, AGENTS.md, CLAUDE.md, CONTRIBUTING.md, CHANGELOG.md, SECURITY.md, LICENSE
├── pyproject.toml, uv.lock, Makefile, .python-version, .env.example
├── .gitignore, .gitattributes, .pre-commit-config.yaml
├── .github/workflows/ci.yml
├── .github/ISSUE_TEMPLATE/{bug_report,feature_request}.yml
├── .github/pull_request_template.md
├── src/virtual_insanity/{cli.py,config.py,core,models,execution,observability}
├── policies/default.yaml
├── tests/{conftest.py,unit,integration,security}
├── evals/{README.md,cases/smoke.jsonl}
├── docs/{VISION,ARCHITECTURE,ROADMAP,STATUS,adr,runbooks,security,evals,integrations,sprints}
├── examples/hello_mission.py
└── scripts/doctor.py
```

## 4. Architecture decisions

Followed the prompt: hybrid target architecture documented; Sprint 0 is the smoke path only; LangGraph is real, not simulated.

Deviations / tradeoffs:

- Workspace path is `virtual_insanity` (existing empty folder) rather than renaming the directory.
- `pyyaml` added solely to load `policies/default.yaml`.
- `langchain-core` is a direct dependency because LangGraph node configs use `RunnableConfig`.
- Model “interface” is a descriptor plus `UnconfiguredModelProvider` (testable, no live calls).
- No git commit and no remote, per local operating rules and the prompt’s publication ban.
- Apache 2.0 text is in `LICENSE` with an explicit pending-approval banner.

## 5. Validation evidence

| Command | Exit | Result | Kind |
| --- | --- | --- | --- |
| `uv sync --locked` | 0 | 66 packages checked | live local |
| `uv run ruff check .` | 0 | All checks passed | live local |
| `uv run ruff format --check .` | 0 | 28 files already formatted | live local |
| `uv run mypy src` | 0 | 16 source files, no issues | live local |
| `uv run pytest -q` | 0 | 48 passed, 0 failed, 0 skipped | live local (LangGraph import warning) |
| `uv run vi-agent --help` | 0 | Typer help for doctor/run | live local |
| `uv run vi-agent --version` | 0 | `0.0.1` | live local |
| `uv run vi-agent doctor` | 0 | All required checks PASS; graph compiles as `CompiledStateGraph` | live local |
| `uv run vi-agent run "Hello World" --dry-run` | 0 | `dry_run_completed` steps=1 | live compiled graph |
| `uv run vi-agent run "Hello World"` | 1 | `blocked` steps=0 | live fail-closed |
| `git diff --check` | 0 | No whitespace errors in tracked diff (no commits yet) | live local |
| `git status --short` | 0 | Untracked scaffolding only; no remotes | live local |
| `gitleaks detect` (git history) | 0 | 0 commits scanned; no leaks | blocked for history (empty repo) |
| `gitleaks detect --no-git` | 0 | ~640 KB scanned; no leaks | live working-tree scan |
| Clean venv `uv pip install` + dry-run | 0 | `dry_run_completed` without API keys | live isolated install |
| `env -i` dry-run | 0 | Succeeds with only PATH/HOME + `VI_DATA_DIR` | live isolated env |
| Hosted GitHub Actions | — | Workflow exists; never executed remotely | **not claimed** |

Relevant dry-run output:

```text
dry_run_completed run_id=918b8506-d416-4f0f-8c3e-30c06f409410 steps=1
Virtual Insanity smoke path completed
```

Doctor used `/home/raul-mermans/.local/share/virtual-insanity` when `VI_DATA_DIR` was unset. Tests isolate to temp dirs.

LangGraph 0.6.11 emits `LangChainPendingDeprecationWarning` about `allowed_objects` on import. That is an upstream warning, not a test failure.

## 6. Test results

- **Total:** 48
- **Passed:** 48
- **Failed:** 0
- **Skipped:** 0

Coverage includes contract validation, unique run IDs, budgets, modes, settings, compiled graph execution, terminal status, live-run block, adapter denial, JSONL persistence and permissions, explicit trace failures, objective/secret absence in traces, gitignore of runtime files, socket block during smoke, disabled external tracing, isolated data dirs, and CLI help/version/doctor/dry-run/error codes.

## 7. Security and privacy

- Gitleaks working-tree scan: no leaks. Git history scan was empty (no commits).
- Runtime storage: platform data dir or `VI_DATA_DIR`; gitignored traces/`.env`/checkpoints.
- Network: smoke tests patch `socket.socket.__init__`; dry-run completed. Isolated `env -i` run had no credentials.
- Telemetry: `LANGCHAIN_TRACING_V2=false` / `LANGSMITH_TRACING=false` applied by settings.
- Remaining: no sandbox, no model-injection defenses, no screenshot pipeline, no durable auth, operator account is the trust boundary. CI secret scan is configured but not hosted-proven.

## 8. Acceptance criteria

| Criterion | Verdict |
| --- | --- |
| Repository initialized | PASS |
| Reproducible `uv.lock` | PASS |
| Package metadata and install | PASS (including clean venv) |
| Canonical Markdown | PASS |
| ADRs and boundaries | PASS |
| Real LangGraph compiles and executes | PASS |
| Mission contracts validated | PASS |
| CLI works | PASS |
| Doctor checks meaningful | PASS |
| Dry-run deterministic and bounded | PASS |
| Local trace events | PASS |
| Runtime data excluded from git | PASS |
| External telemetry disabled | PASS |
| Unsupported execution fail-closed | PASS |
| Test suite passes | PASS |
| Lint and typecheck pass | PASS |
| Secret scanning | PASS (`--no-git`); git-history scan BLOCKED until first commit |
| CI config exists; locally analogous commands run | PASS workflow file; hosted GHA **not** PASS |
| STATUS matches reality | PASS |
| Ready for Sprint 1 without speculative adapters | PASS |
| Production-ready / functional CUA | NOT APPLICABLE (explicitly not claimed) |
| License published as Apache 2.0 | NOT APPLICABLE (pending approval) |
| Remote/push/publish | NOT APPLICABLE (forbidden without authorization) |

## 9. Remaining limitations

No planner, no live models, no programmatic/browser/visual adapters, no Playwright/Ollama/FastAPI/MCP/GAIA/OSWorld, no durable checkpoints, no Reeprov adapter, no IRIS/HALO integration, no public deployment, no hosted CI evidence, license unapproved.

## 10. Git status

- **Branch:** `sprint/00-project-foundations` (from `main`, no commits)
- **Files:** all Sprint 0 scaffolding untracked (see `git status --short`)
- **Diff summary:** new project; no commit SHA
- **Remote operations:** none

## 11. Recommended next sprint

**Sprint 1 — Agent Core:** add a bounded LangGraph planner that can call a local or explicitly configured model through the existing provider seam, emit plan/act nodes, and still fail closed on world actions. Smallest GAIA-relevant increment: a graph that produces a structured plan and a terminal `MissionResult` without executing tools.

Do not start Sprint 1 in this report.
