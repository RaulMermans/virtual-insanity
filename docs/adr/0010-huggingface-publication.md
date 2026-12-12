# ADR 0010 — Hugging Face publication and certification

- **Status:** Accepted (process)
- **Context:** The project should support the Agents course and a public engineering artifact without leaking private runs.
- **Decision:** GitHub is the engineering source. Hugging Face publication is a manual, reviewed snapshot. Course certificates are separate evidence, not README badges until earned.
- **Alternatives:** Auto-sync every commit to HF; treat HF as primary.
- **Consequences:** No HF token in Sprint 0 CI. Publication review is documented in `docs/integrations/hugging-face.md`.
- **Tradeoffs:** Slower public updates versus fewer accidental leaks.
- **Reconsider if:** The course requires a live Space earlier — still gate secrets and traces.
