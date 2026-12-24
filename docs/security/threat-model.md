# Threat model

| Threat | Sprint 1 mitigation | Planned |
| --- | --- | --- |
| Prompt injection | Allowlisted tools; JSON schema; untrusted observation labels; document injection tests | Instruction hierarchy |
| Excessive agency | Budgets, deadline, two recoveries max | Confirmation for side effects |
| Arbitrary code execution | No eval/shell; AST calculator; `python_execute` blocked | Isolated container worker |
| Credential exposure | `.env` gitignored; metadata allowlist; sanitized provider errors; secret-like trace redaction | Secret scanner in CI |
| Screenshot leakage | Visual screenshots stay in private run state; default traces store refs only; `VI_VISUAL_RECORD=1` is local | Never upload automatically |
| Unauthorized filesystem access | Per-mission workspace; file ids; no home-directory tools; exclusive mission dirs | Same |
| Path traversal / symlink writes | lstat before resolve; O_NOFOLLOW copies; regular-file open; export no-overwrite | Same |
| False-positive mission success | Trusted oracles only; checksum ≠ correctness | Same |
| Late writes after timeout | Kill isolated workers; close workspace | Same |
| Browser attacks | Fresh context by default; fixture origin only in every attachment mode; personal profile locations refused; loopback-only CDP; route abort; no JS eval tool | Open internet remains out of scope |
| SSRF / internal fetch | Research Gateway: no loopback/private/link-local/metadata IPs; pinned connect; no credential URLs; size/time/request budgets | OS netns still not claimed |
| Silent cloud exfiltration | Cloud disabled; Ollama local URL only; no fallback | Explicit opt-in cloud adapter |
| Trace leakage | Local JSONL, no objectives, 0600 files | Export review, optional Reeprov only to private instances |
| Unsafe publication | No publish automation | Manual HF review, secret scan |
| Unbounded execution | `max_steps`, monotonic deadline, model/tool/token budgets, recursion ceiling | Heartbeats, hard kill |
| Permission escalation | Registry permissions, not model labels | Same |
| Host desktop takeover | Visual worker has no host X11/Wayland socket, no `/dev/input`, no Docker socket, no home bind | Same |
| Desktop command injection | xdotool argv templates; typed text charset; key allowlist | Same |
| Unapproved live action | Risk decided by the runtime, not the model; approvals bound to one action and target, single use, expiring; immediate yield on user takeover | Risk labels are heuristic |
| Control of the live bridge | Loopback addresses only; random token per process, checked first; approvals only from the connection that owns the session, with the exact pending id; clients cannot loosen the launch settings; disconnect cancels | Programs running as the same user are trusted; traffic is not encrypted |
| Private windows on the host desktop | Off by default; excluded or private active window blocks capture and input; background ones masked; no native driver | Per-adapter masking tests |
| Misgrounded or stale visual action | Experimental click references bind to an observation and a fresh screenshot; scene text stays untrusted | Visual ambiguity remains possible |

Assume the operator's user account is the trust boundary. This process is not a secure enclave.
