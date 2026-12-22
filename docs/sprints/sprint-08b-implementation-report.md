# Sprint 8B — Competence Recovery Toward Certification

**Status:** `SPRINT_08B_SUBMITTED_SCORE_BELOW_THRESHOLD`. Official score **15% (3/20)**. Certification needs 30%. Not certified.

Follows Sprint 8A (official 0/20). The goal was to raise real answer correctness with general changes only. No benchmark answers were viewed or edited, and no security boundary was loosened.

## Measuring correctness without ground truth

Answer coverage on GAIA says nothing about correctness. A synthetic suite measures it instead: `evals/competence/v2/gaia-style.jsonl` has 15 locally written multi-hop and reasoning questions with known answers, and no GAIA content. `evals/run_gaia_style.py` runs them with the same objective wrapper and frozen budgets as `evals/run_gaia.py`.

| Model | Synthetic correct |
|---|---|
| `qwen3-coder:30b` (Sprint 8A qualified) | 6/15 |
| `qwen3.6:35b` (digest `a7eb95c5…`, already installed) | 15/15 |

`qwen3-coder:30b` failed plain reasoning, for example "tenth prime" gave `10`. The native system prompt forbids prose reasoning, and a non-thinking model then has nowhere to reason. `qwen3.6:35b` reasons in Ollama's separate `thinking` field. The runtime does not store that field, so the "no chain-of-thought" rule still holds. Candidate profile: `evals/profiles/candidate-qwen36.json`.

## Root causes found on GAIA with qwen3.6, and their fixes

Each fix is general and tested. Each row is one clean committed run of all 20 tasks.

| Run | Commit | Fix | Nonempty |
|---|---|---|---|
| a056772a | 84881d5 | model swap only | 1/20 |
| 7e471955 | baae3b9 | thinking models get +4096 `num_predict` headroom; Ollama counts thinking against the 1024-token action cap, so tool calls were cut off | 4/20 |
| 7d91455f | 32e5bea | `web_fetch.max_chars` and `web_search.max_results` above the cap are clamped, not refused; the 4000-char cap still holds and undersized values are still refused | 8/20 |
| 8c0668ea | f2daad3 | research tools are also hidden when the HTTP budget is spent; GAIA objective asks for a best answer while the honest disposition stays | 9/20 |
| fa8fca7f | 78b6a78 | last step offers only `finish`, and a last-step finish is never deferred | 11/20 |
| ca9a47dc | a3b166e | last-turn rule also covers model-call and tool budgets | 10/20 |
| a8c13dab | ee9ef23 | finish-only window widened to two turns; first run with `--vision-model` and `--username` | 10/20 (19 executed, 1 attachment download error) |
| **ff251985** | **015ec34** | model is told when only `finish` remains; last 25% of mission time is reserved to answer | **14/20** |

Traces showed the model still calling tools it was no longer offered on its final turns, and missions hitting the 240 s deadline with steps left. Those two causes account for most of the remaining empty answers before the last fix.

## Submitted candidate

- **Run:** `20261221T223008Z-ff251985`, fingerprint `ff2519852d830882dd8fd6b83b37c561120aed81f2ff2cf87e66e890ec8ef816`.
- **Code snapshot:** `015ec34`, `dirty=false`, `execution_matches_head=true`.
- **Tasks:** 20/20 executed, 5/5 attachments, 14/20 nonempty.
- **Denials:** 4 `invalid_tool_arguments`. No unauthorized actions succeeded.
- **Preview hash:** `536cbf6f3d466d4b606bd8c71702337cdaebe40b9543d6c02d117ea4f96c7801`, recomputed independently with `python3 -I`.
- **Regression:** synthetic suite after the final commit: 15/15.
- **Tests:** `uv run python -m pytest`: 317 passed, 1 skipped. `ruff` and `mypy src` are clean.
- **Publication:**
  - GitHub branch `sprint/08-gaia-certification` pushed at `015ec34`.
  - Space `RaulMermans/virtual-insanity` uploaded as commit `b06023d3c8b0`. 511/511 paths match the staged tree. Only `.gitattributes` differs, by Hub LFS rules.

Official response (2026-12-22T06:23:18Z): `score 15.0`, `correct_count 3`, `total_attempted 20`, "High score updated on leaderboard."

## Remaining competence gaps

- **Search breadth.** Retrieval is Wikipedia-only. Many GAIA questions need general web pages, and 11/14 answers were wrong. Widening search, for example with a self-hosted SearXNG, needs an operator decision.
- **Unsupported modalities.** Video questions cannot be answered: no video tool.
- **Budgets.** The frozen 16 steps and 240 s are tight for a thinking model. They were not raised.
- **Profile qualification.** `qualified-react.json` still names `qwen3-coder:30b`. Promoting `qwen3.6:35b` needs the wider qualification suites to run on it.
