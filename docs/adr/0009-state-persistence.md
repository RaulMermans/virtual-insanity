# ADR 0009 — State persistence and durable execution

- **Status:** Accepted (deferred implementation)
- **Context:** LangGraph checkpoints enable recovery, but claiming durability without tests is false.
- **Decision:** Sprint 0 is single-process, in-memory. Document checkpoints as future. Do not add SQLite/Postgres checkpointers yet.
- **Alternatives:** SqliteSaver from day one; custom file snapshots.
- **Consequences:** Process crash loses in-flight smoke runs (acceptable).
- **Tradeoffs:** Less recovery versus no untested durability claims.
- **Reconsider if:** Sprint 1 tool loops need interrupts or human approval that require durable state.
