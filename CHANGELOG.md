# Changelog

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
