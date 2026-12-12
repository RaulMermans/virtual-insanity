# Hugging Face

## Status

GitHub is the engineering source of truth: https://github.com/RaulMermans/virtual-insanity

A Hugging Face repository is created as a reviewed public snapshot when Hub authentication is available. This file is not a claim that a Space, dataset, or eval leaderboard exists.

## Intended flow (future)

1. Keep GitHub as the engineering source of truth.
2. Run evals locally or in CI without secrets in logs.
3. Owner reviews artifacts for traces, keys, and private data.
4. Push a reviewed snapshot to a Hugging Face repo/Space.
5. Record the commit SHA and eval command in `docs/STATUS.md`.

Course work (Agents course, GAIA) uses this public project as the implementation surface. Certification claims require actual course completion evidence.

## Secrets

HF tokens must live in the operator environment or GitHub Actions secrets, never in the tree. CI must not need an HF token for Sprint 0.
