# ADR 0004 — Model-provider abstraction

- **Status:** Accepted (interface only)
- **Context:** Future local (Ollama) and remote providers should not leak into the graph.
- **Decision:** A small descriptor/protocol. Sprint 0 ships `UnconfiguredModelProvider` with `live_inference_supported=false`.
- **Alternatives:** Bind LangChain chat models immediately; bake Ollama into the graph.
- **Consequences:** Settings may name a provider without claiming it works.
- **Tradeoffs:** One extra type versus premature adapters.
- **Reconsider if:** A single provider is mandated by the course in a way that makes the protocol noise — still keep a seam.
