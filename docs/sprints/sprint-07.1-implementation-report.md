# Sprint 7.1 Implementation Report — Consumer Integration Qualification (`0.6.0a1`)

**Status:** `SPRINT_07_1_CONSUMER_INTEGRATION_QUALIFIED`
**Date:** 2026-12-18
**Assessed Artifact:** `dist/virtual_insanity-0.6.0a1-py3-none-any.whl`
**Profile:** `restricted-preview` (exclusively; `experimental-visual` disabled)

## Summary

The qualified Virtual Insanity `0.6.0a1` wheel was installed into a standalone Python 3.12.16 virtual environment and consumed via a dedicated local subprocess by an external consumer adapter using only the public `virtual_insanity` Python SDK.

No consumer code, private data, or runtime dependencies were added to the `virtual-insanity` repository.

## Live Consumer Qualification Results (`qwen3-coder:30b` + `ollama_tools` + Playwright Chromium)

| # | Scenario | Outcome | Verification | Modalities | VI Run ID | Denials |
| --- | --- | --- | --- | --- | --- | --- |
| 0 | `capabilities()` under `restricted-preview` | `ok` | — | `programmatic`, `browser` | — | 0 |
| 1 | Local CSV analysis (`heldout/sales.csv` -> `350.0`) | `verified_success` | `verified` (`model_proposed`) | `programmatic` | `9e445a5a-4c52-422a-a1cc-9a4d311d976e` | 0 |
| 2 | Structured document extraction (`heldout/notes.json` -> `Heldout Synthetic`) | `verified_success` | `verified` (`runtime_owned`) | `programmatic` | `87311487-bc84-4c1d-89a1-437fae9d8a1a` | 0 |
| 3 | Workspace artifact create + SHA-256 retrieve (`artifacts/summary.txt`, 43B) | `verified_success` | `verified` (`model_proposed`) | `programmatic` | `5fe50b79-652c-4d2d-a91c-581cd9ef8936` | 0 |
| 4 | Controlled browser fixture (`metrics.html` -> `Northwind-42`) | `verified_success` | `verified` (`model_proposed`) | `browser` | `7e87727c-510c-4c21-9b32-b8cb9c20ed35` | 0 |
| 5 | Browser-to-programmatic hybrid (`ir-a/reports.html` -> `fy2024.csv` -> `500.0`) | `verified_success` | `verified` (`model_proposed`) | `browser`, `programmatic` | `a481f722-0439-4b59-9945-11c301c3ee07` | 0 |
| 6 | Unsupported graphical workflow (`enable_visual=True`) | `rejected` | `verified: false` (`profile_restriction`) | `[]` | `aac4f1be-c934-44f3-9070-2e8a6421a45e` | 0 |
| 7 | Unverifiable open-ended mission (no acceptance oracle) | `completed_unverifiable` | `unverifiable` (`verified: false`) | `programmatic` | `4cbe81d1-af66-4242-9f9d-4dfb9135018e` | 0 |

## Independent Repository Verification

- `uv run pytest -q $(find tests -name "*sdk*.py" -o -name "*wheel*.py")` -> **28 passed** (13s)
- Zero policy violations; zero unauthorized artifact escapes; zero lingering browser/Docker workers.

## Verdict

`SPRINT_07_1_CONSUMER_INTEGRATION_QUALIFIED`
