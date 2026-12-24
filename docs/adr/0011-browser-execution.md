# ADR 0011 — Bounded fixture browser execution

- **Status:** Accepted for Sprint 3; the user-profile rule is amended by [ADR 0015](0015-interactive-live-agent.md)
- **Context:** Sprint 2.2 closed programmatic competence. Browser work requires an explicit capability, isolation, and no silent “I browsed” finishes.
- **Decision:** Enable Playwright Chromium only per mission (`enable_browser` + fixture root). Serve synthetic fixtures on loopback, map a dedicated hostname, abort other origins, and never attach a user profile. Browser tools share the existing LangGraph authorize/execute loop.
- **Alternatives:** Open-internet browsing; a second browser agent; screenshot/vision control.
- **Consequences:** Programmatic default is unchanged. Hybrid missions can download into workspace inputs and use CSV/PDF tools. Isolation is fixture-only; this is not general web or desktop use.
- **Reconsider if:** A real network namespace becomes the primary boundary, or a live failure proves the six-tool surface is insufficient.
- **Sprint 3.1:** Element identity, context packing, and start-page observation stay inside this decision. Open internet remains out of scope.
