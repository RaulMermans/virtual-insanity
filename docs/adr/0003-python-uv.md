# ADR 0003 — Python 3.12 and uv

- **Status:** Accepted
- **Context:** Need reproducible local and CI environments without global installs.
- **Decision:** Python 3.12, uv for lockfile and `uv sync --locked`.
- **Alternatives:** Poetry/pip-tools/conda; Python 3.11.
- **Consequences:** Contributors must have uv (or follow documented install). CI uses `astral-sh/setup-uv`.
- **Tradeoffs:** Faster, stricter locks versus ecosystem familiarity with pip.
- **Reconsider if:** Packaging constraints block Hugging Face Spaces or a required dependency drops 3.12.
