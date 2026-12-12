# Security

## Reporting

Report vulnerabilities privately to the owner. Do not open public issues that include secrets, traces, screenshots of private desktops, or credentials.

## Current enforcement

- Smoke runtime performs no network I/O, browser launch, or arbitrary code execution.
- Non-dry-run missions and all execution adapters fail closed.
- Default traces exclude objectives and secret-like fields.
- Runtime data is stored outside git by default.

## Not yet enforced

Sandboxing, prompt-injection defenses for model-driven tools, screenshot redaction, durable secret storage, and publication review gates. See `docs/security/threat-model.md`.
