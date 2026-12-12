# ADR 0008 — Public source vs private runtime data

- **Status:** Accepted
- **Context:** The repo should be publishable; operator runs should not.
- **Decision:** Gitignore traces, `.env`, checkpoints, artifacts; issue templates require redaction; CI must not upload runtime traces.
- **Alternatives:** Store traces in-repo for convenience; encrypted git-crypt.
- **Consequences:** Fresh clones have no run history. Docs explain data dirs.
- **Tradeoffs:** Contributors cannot replay someone else's private mission from git.
- **Reconsider if:** A curated, sanitized fixture set is needed — keep it under `evals/` without personal data.
