# Sprint 2.1 plan — Agent Reliability and Model Qualification

## Goal

Correct verification semantics, harden workspaces, make deadlines cancellable for mutating work, improve context and tool filtering, and qualify local models with independent graders. Do not expand execution authority.

## Starting state

- Branch `sprint/02-programmatic-execution` at `bda68e9`, working tree clean, version 0.2.0.
- LangGraph-only orchestration; eleven programmatic tools; `python_execute` blocked.

## Workstreams

1. Verification: trusted acceptance/graders; never verify from unrelated observations or checksums alone.
2. Workspace/export: exclusive create, no overwrite, no dest symlinks, nested export paths, regular-file I/O.
3. Deadlines: set before workspace prep; isolate mutating/expensive tools in killable processes; close workspace on terminate.
4. Context: compress observations while keeping scalars, ids, and errors.
5. Tools: capability filter before model exposure; bounded missing-evidence recovery.
6. Evaluation: competence v1 (~20 tasks), held-out financial, adversarial verification tests, benchmark runner.
7. Local Ollama qualification without downloads or cloud.

## Non-goals

Browser, visual, `python_execute`, MCP, FastAPI, GAIA/OSWorld, Reeprov deployment, Sprint 3.

## Acceptance

Engineering regressions plus independent graders. Competence 80% is a qualification target, not a license to retune tests.
