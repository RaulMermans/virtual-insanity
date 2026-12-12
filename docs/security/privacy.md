# Privacy

Virtual Insanity is public source with private operations.

## Guarantees intended now

- No automatic external telemetry
- No phone-home
- No automatic upload of traces, screenshots, prompts, or files
- No IRIS data access
- No dependency on hosted Reeprov
- Isolated temp dirs in tests

## Data locations

| Kind | Location |
| --- | --- |
| Settings | Environment / optional `.env` |
| Traces | `$VI_DATA_DIR/traces/` |
| Future artifacts | `$VI_DATA_DIR/` subdirs, gitignored |

Linux default: `~/.local/share/virtual-insanity`. Override with `VI_DATA_DIR`.

## Retention

There is no automatic garbage collection. Delete the data directory when a run history should disappear.

## Default trace contents

Event id, run id, type, UTC time, node id, status, optional duration and error class. Not: objective, prompt, model output, arguments, credentials, screenshots, documents.
