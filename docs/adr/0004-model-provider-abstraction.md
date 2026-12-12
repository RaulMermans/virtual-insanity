# ADR 0004 — Model-provider abstraction

- **Status:** Accepted (implemented in Sprint 1)
- **Context:** Local (Ollama) and optional remote providers must not leak into the graph or silently substitute for each other.
- **Decision:** `ModelProvider.complete(ModelRequest) -> ModelCompletion`. `ScriptedProvider` for deterministic tests. `OllamaProvider` for local HTTP to loopback only, with proxy disabled and redirects refused. Tool cards and JSON schemas are passed in-band. Missing token usage is `usage_known=false`, not zero. Cloud names require `VI_ALLOW_CLOUD_INFERENCE` and still fail closed (not implemented). No fallback from Ollama to cloud.
- **Alternatives:** Bind LangChain chat models; bake Ollama into graph nodes.
- **Consequences:** Descriptor reports configured / reachable / operational separately. Provider errors are sanitized.
- **Tradeoffs:** urllib instead of an Ollama SDK keeps the dependency surface small.
- **Reconsider if:** A second local runtime (llama.cpp server) needs the same contract — add another adapter, do not fork the graph.
