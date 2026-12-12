# Threat model

| Threat | Sprint 0 mitigation | Planned |
| --- | --- | --- |
| Prompt injection | No model, no tools | Instruction hierarchy, tool allowlists, untrusted content labeling |
| Excessive agency | Live runs and adapters denied | Budgets, confirmation for side effects |
| Arbitrary code execution | No eval/shell adapter | Sandbox, allowlisted interpreters |
| Credential exposure | `.env` gitignored; metadata allowlist | Secret scanner in CI; redaction helpers |
| Screenshot leakage | No visual path | Default: do not attach images to traces or exports |
| Unauthorized filesystem access | Smoke does not read operator files | Scoped workspaces per run |
| Browser attacks | No browser | Isolated profile, no extension load, URL allowlists |
| Trace leakage | Local JSONL, no objectives, 0600 files | Export review, optional Reeprov only to private instances |
| Unsafe publication | No publish automation | Manual HF review, secret scan |
| Unbounded execution | `max_steps`, timeout fields, graph recursion ceiling | Heartbeats, hard kill |

Assume the operator's user account is the trust boundary. This process is not a secure enclave.
