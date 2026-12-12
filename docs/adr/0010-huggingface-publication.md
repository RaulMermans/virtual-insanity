# ADR 0010 — Hugging Face publication and certification

- **Status:** Accepted (process)
- **Context:** The project should support the Agents course and a public engineering artifact without leaking private runs.
- **Decision:** GitHub is the engineering source. Every authorized push also updates the Hugging Face snapshot (`RaulMermans/virtual-insanity`). Course certificates are separate evidence, not README badges until earned.
- **Alternatives:** GitHub only; auto-sync from CI; treat HF as primary.
- **Consequences:** Operator pushes with `make push-both`. No HF token in CI. Still never upload `.env`, traces, or `.venv`.
- **Tradeoffs:** Two public copies to keep aligned versus a GitHub-only tree.
- **Reconsider if:** The course requires a live Space earlier — still gate secrets and traces.
