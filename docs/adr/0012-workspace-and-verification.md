# ADR 0012 — Workspace isolation and independent verification

- **Status:** Accepted (Sprint 2)
- **Context:** Sprint 1 treated a nonempty model finish as success and had no filesystem scope. Sprint 2 needs real files without turning the process into a general computer-use agent.
- **Decision:** Each live mission gets a workspace under `VI_DATA_DIR/workspaces/<run_id>` with inputs, tmp, artifacts, and meta. The model sees file ids, not personal paths. Writes require policy `allow_workspace_write` and mission `workspace_write` (CLI `--output-dir`). Verification is a separate node: `succeeded` requires evidence from tool outputs or independently hashed artifacts. Unsupported or unverifiable objectives are labeled as such. PDF extraction uses `pypdf` (BSD) rather than AGPL PyMuPDF. `python_execute` is omitted until a non-root, no-network container worker is approved and tested.
- **Alternatives:** Host-path tools; SQL over CSV; `exec` sandbox; trust model file claims.
- **Consequences:** More tools and tests; small models may fail multi-file missions; Docker presence is not sandbox readiness.
- **Reconsider if:** An approved container image and kill-on-timeout tests exist.
