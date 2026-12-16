# Privacy

Virtual Insanity is public source with private operations.

## Guarantees intended now

- No automatic external telemetry
- No phone-home
- No automatic upload of traces, screenshots, prompts, or files
- No IRIS data access
- No dependency on hosted Reeprov
- Isolated temp dirs in tests
- Telemetry restrictions applied in `load_settings`, CLI entry, and `run_mission`

## Data locations

| Kind | Location |
| --- | --- |
| Settings | Environment / optional `.env` |
| Traces | `$VI_DATA_DIR/traces/` |
| Workspaces | `$VI_DATA_DIR/workspaces/<run_id>/` |
| Visual recordings | `$VI_DATA_DIR/visual/<run_id>/` when `VI_VISUAL_RECORD=1` |
| Visual diagnostics | `$VI_DATA_DIR/workspaces/<run_id>/private/desktop/diagnostics.json` when `VI_VISUAL_DIAGNOSTICS=1` |
| Vision usage | `$VI_DATA_DIR/workspaces/<run_id>/private/desktop/vision-usage.json` for visual runs |

Linux default: `~/.local/share/virtual-insanity`. Override with `VI_DATA_DIR`. Blank `VI_DATA_DIR` is treated as unset so copying `.env.example` cannot redirect storage into the repo.

## Retention

There is no automatic garbage collection. Delete the data directory when a run history should disappear.

## Default trace contents

Event id, run id, type, UTC time, node id, status, optional duration, error class, provider/model identity, canonical tool id, auth decision, budget counters, verification status, workspace id, artifact id, context item counts, browser lifecycle and modality transitions. Not: objective, prompt, model output, arguments, credentials, screenshots, cookies, raw page HTML, documents, personal filesystem paths, expected grader answers. Secret-like strings in otherwise permitted fields are redacted. Full run observations stay in the private workspace/process; only compressed untrusted observations go to the model.

Opt-in visual diagnostics contain model action proposals as executed tool arguments/results, interpreted scene text, bounded raw vision responses, and per-call token usage. They do not collect private chain-of-thought. Public evaluation summaries omit raw vision responses. Default traces remain unchanged. The desktop session retains at most two screenshot byte buffers in memory; explicit recordings are kept separately when enabled.
