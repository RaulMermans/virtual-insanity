# Workspace execution

Live missions copy `--input` files into an isolated workspace. The agent may only read those copies and write artifacts if `--output-dir` is set.

```bash
uv run vi-agent run "Analyse the supplied sales data" \
  --provider scripted \
  --input ./examples/fixtures/sales.csv \
  --output-dir ./mission-output \
  --json
```

`--provider scripted` still needs a queued completion list in-process; CLI scripted runs without a script fail closed. For a real model:

```bash
uv run vi-agent run "Analyse the supplied sales data" \
  --provider ollama \
  --model hf-qwen3-0.6b-bf16:50968a4 \
  --input ./examples/fixtures/sales.csv \
  --output-dir ./mission-output \
  --json
```

## Layout

`$VI_DATA_DIR/workspaces/<run_id>/{inputs,tmp,artifacts,meta}`

Inputs are copied with `O_NOFOLLOW`. Symlinks, traversal, oversize files, and unknown types are rejected. Manifests list file ids, types, sizes, checksums — not home-directory paths.

## Permissions

`artifact_write` is `write`. Default policy allows workspace writes only when the mission opts in. Shell, eval, host filesystem, and network tools remain absent.

## Doctor

`vi-agent doctor` reports workspace probe status and `python_execute: blocked`.
