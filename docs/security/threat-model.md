# Threat model

| Threat | Sprint 1 mitigation | Planned |
| --- | --- | --- |
| Prompt injection | Allowlisted tools; JSON schema; no CoT persistence | Instruction hierarchy, untrusted content labeling |
| Excessive agency | Budgets, deadline, two recoveries max | Confirmation for side effects |
| Arbitrary code execution | No eval/shell; AST calculator | Sandbox, allowlisted interpreters |
| Credential exposure | `.env` gitignored; metadata allowlist; sanitized provider errors | Secret scanner in CI; redaction helpers |
| Screenshot leakage | No visual path | Default: do not attach images to traces or exports |
| Unauthorized filesystem access | Tools use in-memory synthetic data; traces contained | Scoped workspaces per run |
| Path traversal / symlink writes | Run id validation; resolve + `is_relative_to`; refuse symlink trace files | Same |
| Browser attacks | No browser | Isolated profile, URL allowlists |
| Silent cloud exfiltration | Cloud disabled; Ollama local URL only; no fallback | Explicit opt-in cloud adapter |
| Trace leakage | Local JSONL, no objectives, 0600 files | Export review, optional Reeprov only to private instances |
| Unsafe publication | No publish automation | Manual HF review, secret scan |
| Unbounded execution | `max_steps`, monotonic deadline, model/tool/token budgets, recursion ceiling | Heartbeats, hard kill |
| Permission escalation | Registry permissions, not model labels | Same |

Assume the operator's user account is the trust boundary. This process is not a secure enclave.
