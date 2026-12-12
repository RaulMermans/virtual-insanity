# ADR 0006 — Evaluation and observability

- **Status:** Accepted
- **Context:** Demos are not evidence. Traces must not become a second prompt dump.
- **Decision:** Versioned lifecycle events; synthetic smoke + scripted agent evals now; optional live Ollama qualification; GAIA/OSWorld later without answer leakage.
- **Alternatives:** Only LangSmith; only pytest; logging full payloads.
- **Consequences:** Default traces are sparse. Eval scores wait for real harnesses.
- **Tradeoffs:** Harder post-hoc debugging versus privacy and honesty.
- **Reconsider if:** Sparse traces block Sprint 1 debugging — add an explicit `--trace-verbose` that remains local.
