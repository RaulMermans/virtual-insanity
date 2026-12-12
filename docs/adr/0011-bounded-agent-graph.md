# ADR 0011 — Bounded LangGraph agent graph

- **Status:** Accepted (Sprint 1)
- **Context:** Sprint 0 proved a compiled graph. Sprint 1 needs model-driven tool use without a custom while-loop or unrestricted function calling.
- **Decision:** Keep LangGraph as the only orchestrator. Dry-run stays the smoke graph. Live runs compile a second `StateGraph`: initialize → reason → authorize → execute → observe → verify → recover/continue → finalize. The model proposes JSON actions; the registry and policy authorize them.
- **Alternatives:** Prebuilt ReAct agent; custom Python loop; LangChain `create_agent`.
- **Consequences:** Two compiled graphs, one dispatch in `run_mission`. Recursion, monotonic deadline from intake, and call/token/tool budgets bound execution. Sprint 2 adds workspace init before the live graph.
- **Tradeoffs:** More nodes than a hidden loop, but authorization and recovery stay deterministic.
- **Reconsider if:** Interrupts or durable checkpoints become required — still stay on LangGraph.
