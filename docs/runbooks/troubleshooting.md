# Troubleshooting

## `live execution requires --provider`

Live runs need `--provider scripted` or `--provider ollama` (or `VI_MODEL_PROVIDER`). There is no cloud fallback. `--dry-run` still runs the smoke graph.

## HALO refuses a request

- `halo_unauthorized`: the application is not registered, or the token is wrong. The HALO owner registers it. Put the token in a file only you can read and set `VI_HALO_TOKEN_FILE`.
- `halo_request_unsupported`: the request holds a picture or exceeds a HALO limit. Nothing was sent.
- The runtime does not switch to Ollama by itself. For a standalone run, set `VI_MODEL_PROVIDER=ollama`.

## Ollama not reachable / model not operational

Doctor reports `configured`, `reachable`, and `operational` separately. List models with `ollama list`. Do not pull models unless the operator asks. Default base URL is `http://127.0.0.1:11434`.

## Doctor fails `data_dir`

Set `VI_DATA_DIR` to a writable path **outside** the repository. On Linux the default is `~/.local/share/virtual-insanity`. Leave it unset in `.env` rather than blank.

## Trace storage error

The sink raises on write failure, invalid run ids, path escape, symlink targets, or when `VI_TRACE_ENABLED=false`.

## LangSmith / unexpected network

`apply_external_telemetry_restrictions()` sets `LANGCHAIN_TRACING_V2=false`, `LANGSMITH_TRACING=false`, and `LANGGRAPH_STRICT_MSGPACK=true`. Smoke tests patch sockets. Ollama live runs talk only to localhost.

## Import or graph compile errors

Use `uv sync --locked` so `langgraph` matches `uv.lock`. Do not install the package with a different Python than 3.12.

## Mypy noise from LangGraph

Type-check `src` only (`uv run mypy src`). If a new LangGraph release breaks types, pin in `uv.lock` rather than disabling strict mode.
