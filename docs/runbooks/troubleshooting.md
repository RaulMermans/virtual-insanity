# Troubleshooting

## `live execution is not implemented`

Pass `--dry-run`. Non-dry-run is blocked until an adapter ships.

## Doctor fails `data_dir`

Set `VI_DATA_DIR` to a writable path. On Linux the default is `~/.local/share/virtual-insanity`.

## Trace storage error

The sink raises on write failure or when `VI_TRACE_ENABLED=false`. Enable tracing or fix permissions (directories `0700`, files `0600` where the OS allows).

## LangSmith / unexpected network

`load_settings()` sets `LANGCHAIN_TRACING_V2=false` and `LANGSMITH_TRACING=false`. Unset provider API keys. Smoke tests patch sockets and should not connect.

## Import or graph compile errors

Use `uv sync --locked` so `langgraph` matches `uv.lock`. Do not install the package with a different Python than 3.12.

## Mypy noise from LangGraph

Type-check `src` only (`uv run mypy src`). If a new LangGraph release breaks types, pin in `uv.lock` rather than disabling strict mode.
