# ADR 0001 — LangGraph as canonical orchestration

- **Status:** Accepted (Sprint 0)
- **Context:** The engine needs a real graph, not a hidden while-loop, and must stay compatible with the Hugging Face agents curriculum.
- **Decision:** Own orchestration with a compiled LangGraph `StateGraph`.
- **Alternatives:** Custom loop; smolagents/CrewAI/AutoGen; raw LangChain chains.
- **Consequences:** We depend on LangGraph releases and keep langchain-core as a transitive/supporting library.
- **Tradeoffs:** Framework coupling versus inspectable graphs and community skill transfer.
- **Reconsider if:** LangGraph cannot express required interrupts/checkpoints after Sprint 1, or it becomes unmaintained.
