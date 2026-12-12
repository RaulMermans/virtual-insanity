# Changelog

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
