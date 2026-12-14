# ADR 0013 — Controlled Research Gateway

- **Status:** Accepted (Sprint 4)
- **Context:** Fixture-browser competence is not open-internet evidence. GAIA needs public retrieval without turning Chromium into a general browser.
- **Decision:** Add `web_search`, `web_fetch`, and `web_download` on the existing LangGraph loop. Tools stay programmatic, hidden unless `--enable-research` and policy `allow_research`. Destinations are DNS-resolved and pinned; private/loopback/metadata addresses are blocked. Default search provider is the documented MediaWiki API (`wikipedia`). Brave Search is optional and requires `VI_SEARCH_API_KEY`.
- **Alternatives:** Open the fixture browser to the public internet; scrape search-engine HTML; add a second research agent.
- **Consequences:** Programmatic-only remains the default. Chromium stays fixture-only. Retrieved text is untrusted. The GAIA scoring client is not a tool.
- **Tradeoffs:** Wikipedia search is weaker than a commercial web index. That limitation is reported rather than bypassed by scraping.
- **Reconsider if:** A paid search key is available and terms allow it, or retrieval cannot enforce destination checks.
