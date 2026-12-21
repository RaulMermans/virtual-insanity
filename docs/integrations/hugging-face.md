# Hugging Face

## Status

GitHub is the engineering source of truth: https://github.com/RaulMermans/virtual-insanity

Public Hub snapshot (model repo, not a Space or eval leaderboard): https://huggingface.co/RaulMermans/virtual-insanity

Required course Space (separate from the model repo): https://huggingface.co/spaces/RaulMermans/virtual-insanity

Authorized model-repo publishes go to GitHub and the Hub model snapshot together. Use `make stage-hf` then `make push-both STAGE_DIR=...` after a local commit. Working-tree `hf upload .` with excludes is no longer the path. Space publication uses `make stage-hf-space` and is a separate upload.

A Gradio Space shell lives in `spaces/`. It is not a hosted Ollama gateway.

Sprint 8 found the public model repository tip still containing `.pytest_cache/`, `.virtual-insanity/`, and `evals/diagnostics/`. Further Hub publication is frozen until that exposure is remediated and re-audited. The required Space was unpublished at that audit. Do not rewrite Hub history or delete repositories without explicit owner approval.

## Publish flow

1. Commit on GitHub’s branch (`main` or `sprint/…`).
2. `make stage-hf STAGE_DIR=/tmp/vi-hf-stage` builds a git-archive snapshot.
3. Review that staging directory, then `make push-both STAGE_DIR=/tmp/vi-hf-stage`.
4. Record the GitHub SHA in sprint reports when the snapshot matters.

Course work (Agents course, GAIA) uses this public project as the implementation surface. Certification claims require actual course completion evidence.

## Secrets

HF tokens must live in the operator environment (`hf auth login`), never in the tree. CI must not need an HF token for default quality checks.
