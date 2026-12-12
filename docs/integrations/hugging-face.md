# Hugging Face

## Status

GitHub is the engineering source of truth: https://github.com/RaulMermans/virtual-insanity

Public Hub snapshot (model repo, not a Space or eval leaderboard): https://huggingface.co/RaulMermans/virtual-insanity

Authorized publishes go to **both**. Use `make push-both` after a local commit.

## Publish flow

1. Commit on GitHub’s branch (`main` or `sprint/…`).
2. `make push-both` pushes `origin` and uploads a snapshot to Hugging Face.
3. Exclude secrets and runtime data (the Makefile target already does).
4. Record the GitHub SHA in sprint reports when the snapshot matters.

Course work (Agents course, GAIA) uses this public project as the implementation surface. Certification claims require actual course completion evidence.

## Secrets

HF tokens must live in the operator environment (`hf auth login`), never in the tree. CI must not need an HF token for default quality checks.
