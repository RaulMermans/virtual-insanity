# Visual desktop runbook

Opt-in isolated X11 worker. Not the operator's desktop. Not OSWorld.

## Requirements

- Docker daemon the operator can run without `--privileged`.
- Worker image `virtual-insanity-desktop:s5` built from `workers/desktop/Dockerfile` (`debian:bookworm-slim` plus xvfb, openbox, xdotool, scrot, python3-tk, mousepad, galculator).
- Local Ollama loopback. Primary: `qwen3-coder:30b`. Vision: `VI_VISION_MODEL=qwen2.5vl:7b`.
- Do not mount host `$HOME`, `/tmp/.X11-unix`, `/dev/input`, or the Docker socket.

## Build

```bash
docker build -t virtual-insanity-desktop:s5 workers/desktop
```

or `uv run python evals/run_visual.py --build-image --stage A`.

## Isolation (actual)

`docker run --network none --read-only --cap-drop ALL --security-opt no-new-privileges:true --user 1000:1000 --cpus 1.0 --memory 512m --pids-limit 128` plus tmpfs for `/tmp` and `/home/viworker`. Models stay on the host Ollama transport.

Limitations: this is still a local Docker engine, not a hardware enclave. The operator account can `docker inspect`. Isolation is against the model, not against the operator.

## Mission flags

```bash
vi-agent run "Click Confirm on the virtual desktop" \
  --provider ollama --model qwen3-coder:30b \
  --enable-visual --visual-only --timeout 240 --max-steps 16
```

Programmatic-only remains the default. `--visual-only` hides file writes, browser DOM, research, and `artifact_write`.

Detailed PNGs: `VI_VISUAL_RECORD=1` writes under `$VI_DATA_DIR/visual/<run_id>/`. Default JSONL traces store screenshot references only.

## Qualification

```bash
VI_VISION_MODEL=qwen2.5vl:7b uv run python evals/run_visual.py --stage all --build-image
```

- A: screenshot + vision grounding vs known widget bounds  
- B: deterministic click using evaluator-side bounds  
- C: LangGraph visual-only suite `evals/cases/desktop.jsonl`

Do not rerun GAIA as part of this path.
