# Sprint 3.1 plan — Browser Intelligence

Preserve Sprint 3 (`sprint/03-browser-execution`, 5/11 recorded). Improve fixture browsing without expanding authority.

## Scope

1. Reproduce classified Sprint 3 failures with opt-in diagnostics (no chain-of-thought).
2. Browser-aware context: keep current page (title, location, generation, values, refs, actions) under a real serialized budget. No RAG.
3. Reliable element identity, explicit `/index.html` start observation, no silent download filesystem fallback.
4. Distinct capability claims: runtime vs enabled vs fixture vs public internet.
5. Version graders (`competence-v1-r4`); leave Sprint 3 JSON untouched.
6. Path containment via `relative_to`, exact hostname, doctor claims, worker timeout cleanup.
7. Config B live suite; Config C working-state only if B misses 9/11.

## Out of scope

Open internet, GAIA, Hugging Face publish, visual desktop, Reeprov, Sprint 4.
