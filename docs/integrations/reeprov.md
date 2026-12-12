# Reeprov

Virtual Insanity must not depend on a public Reeprov deployment.

## Intended relationship

```text
Virtual Insanity
    → structured execution events
    → optional Reeprov adapter
    → private Reeprov instance
```

## Status

No adapter. No assumed compatibility with Reeprov's current API or trace schema.

A future adapter must:

1. Read Reeprov's actual ingestion contract.
2. Map Virtual Insanity events explicitly.
3. Stay optional and local/private.
4. Keep default traces inside Virtual Insanity if Reeprov is absent.

Do not modify Reeprov from this repository.
