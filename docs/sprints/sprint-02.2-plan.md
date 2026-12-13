# Sprint 2.2 plan — Tool Intelligence

## Goal

Improve live agent competence through tool-interface engineering and controlled protocol experiments. LangGraph remains the only orchestrator. Do not add browser, desktop, sandboxed Python, or Reeprov.

## Starting state

Sprint 2.1 on `sprint/02.1-agent-reliability` at version 0.2.1. Live Qwen3-Coder 30B scored 12/20 independently graded development tasks. CSV, artifact, and financial missions failed.

## Workstreams

1. Reproduce failed missions with local opt-in diagnostics (no chain-of-thought).
2. Complete model-facing schemas from canonical contracts; actionable validation errors.
3. Protocols A/B/C: frozen JSON v1, improved JSON v2, native Ollama tools.
4. Bounded context continuity; optional experimental working state.
5. Versioned grader corrections; trajectory metrics from events.
6. Live comparison on installed models only.

## Non-goals

Runtime rewrite, RAG, long-term memory, multi-agent, new modalities, extra infrastructure.
