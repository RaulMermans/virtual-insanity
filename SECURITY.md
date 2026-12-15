# Security

## Reporting

Report vulnerabilities privately to the owner. Do not open public issues that include secrets, traces, screenshots of private desktops, or credentials.

## Current enforcement

- Dry-run smoke performs no network I/O, browser launch, or arbitrary code execution.
- Live runs require an explicit provider and only execute allowlisted read-only tools after authorization.
- Visual desktop tools are denied unless `--enable-visual` and the isolated worker is ready. They never attach to the host display.
- Browser, shell, eval, and write tools remain denied unless a mission and policy explicitly authorize them.
- Default traces exclude objectives, prompts, arguments, and secret-like fields.
- Trace files cannot escape the configured traces directory.
- Runtime data is stored outside git by default.
- External tracing is forced off at supported entry points.

## Not yet enforced

Sandboxing beyond tool allowlists, prompt-injection defenses for arbitrary untrusted documents, screenshot redaction, durable secret storage, and publication review gates. See `docs/security/threat-model.md`.
