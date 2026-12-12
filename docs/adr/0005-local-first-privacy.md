# ADR 0005 — Local-first, private-by-default

- **Status:** Accepted
- **Context:** Public code will operate on private desktops and files.
- **Decision:** Local JSONL traces; force LangSmith/LangChain tracing off; no phone-home; data dir outside git.
- **Alternatives:** Cloud observability by default; optional anonymous metrics.
- **Consequences:** Debugging is local unless the operator exports files. Reeprov stays optional and private.
- **Tradeoffs:** Less automatic insight versus a trustworthy default.
- **Reconsider if:** A clearly consented, documented opt-in exporter is needed for eval sharing — still off by default.
