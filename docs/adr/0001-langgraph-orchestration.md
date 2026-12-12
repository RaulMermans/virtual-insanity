# ADR 0001 — LangGraph as canonical orchestration

- **Status:** Accepted (Sprint 0; Sprint 1 still holds)
- **Context:** The engine needs a real graph, not a hidden while-loop, and must stay compatible with the Hugging Face agents curriculum.
- **Decision:** Own orchestration with compiled LangGraph `StateGraph`s (smoke + agent). Runtime is LangGraph 1.3.3 after CVE-2026-28277.
- **Alternatives:** Custom loop; smolagents/CrewAI/AutoGen; raw LangChain chains.
- **Consequences:** We depend on LangGraph releases and keep langchain-core as a transitive/supporting library.
- **Tradeoffs:** Framework coupling versus inspectable graphs and community skill transfer.
- **Reconsider if:** LangGraph cannot express required interrupts/checkpoints after Sprint 1, or it becomes unmaintained.
