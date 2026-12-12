# Reeprov

Virtual Insanity must not depend on a public Reeprov deployment. Reeprov was not modified.

## Intended relationship

```text
Virtual Insanity
    → structured execution events
    → optional Reeprov adapter
    → private Reeprov instance
```

## Status

No adapter. No connection. Compatibility is documented, not implemented.

## Virtual Insanity event fields a future adapter must map

| Field | Meaning |
| --- | --- |
| `event_type` | Lifecycle, tool, auth, verify, workspace, artifact, budget |
| `modality` | Execution modality (`programmatic` today) |
| `tool_id` | Canonical registry id or `unregistered_tool` |
| `action_id` | Runtime-issued `act-NNNN` |
| `workspace_id` | Mission workspace id |
| `artifact_id` | Workspace artifact id |
| `duration_ms` | Node/tool duration when known |
| `failure_class` / `error_class` | Canonical enumerations |
| `budget_*` / `budget_usage_known` | Consumption; missing usage is not zero |
| `verification_status` | `verified`, `unverifiable`, `insufficient_evidence`, `unsupported` |
| `context.selected` | How many compressed observations were sent to the model (not the contents) |
| `operation.cancelled` | Timeout/cancel; mutating workers are killed and the workspace is closed |
| evaluation results | Produced by `evals/run_benchmark.py`, not by the runtime; a future adapter would ingest them as a separate evaluation stream |

Default traces still omit raw file contents, prompts, screenshots, tool arguments, and personal paths.

A future optional adapter must:

1. Read Reeprov's actual private ingestion contract.
2. Map these fields explicitly.
3. Target only an explicitly configured private instance.
4. Keep local JSONL if Reeprov is absent.

Do not ingest to a public Reeprov deployment from this repository.
