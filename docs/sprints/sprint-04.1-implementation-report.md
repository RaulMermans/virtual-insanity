# Sprint 4.1 implementation report

**Project:** Virtual Insanity 0.4.0  
**Maturity (evidence-backed):** Bounded LangGraph agent with research tools, fixture browser, and fail-closed attachment tools. Not a computer-use agent. Not GAIA-certified.  
**Date:** 2026-12-14  
**Branch:** `sprint/04.1-multimodal-research`  
**Commit:** none (no commit, push, publish, or scoring submit)

Engineering acceptance is separate from competence. Answer coverage is not accuracy.

## 1. Starting state

Sprint 4 branch `sprint/04-controlled-research-gaia` preserved. Qualified profile unchanged:

- Model: `qwen3-coder:30b`
- Digest: `06c1097efce0431c2045fe7b2e5108366e43bee1b4603a7aded8f21689e90bca` (matched live)
- Protocol: `ollama_tools`
- Strategy: `react` (plan_execute remains experimental)
- Continuity, progress recovery, working state: on

Sprint 4 private `~/.local/share/virtual-insanity/gaia/manifest.json` was not overwritten. Historical eval JSON was not rewritten.

## 2. Security corrections

`research/http.py` now:

- Strips sensitive headers off the first origin; never follows credentialed redirects
- Rejects unexpected redirects for POST/body (scoring submit uses `allow_redirects=False`)
- Bounds redirect-body reads (4 KiB)
- Applies elapsed-time and byte limits across the hop chain
- Rejects truncated/incomplete downloads when `require_complete=True`
- Pins destination IP and verifies TLS hostname (unchanged)

`ResearchBudget` counts tool calls and HTTP requests separately (`max_requests` vs `max_http_requests`). Timed-out non-isolated tools set `workspace.cancel_event`; ingest/write check a durable `meta/closed` marker.

Chromium internet remains fixture-only.

## 3. Search provider

Wikipedia/MediaWiki remains the default. `VI_SEARCH_API_KEY` / `BRAVE_API_KEY` unset → Brave **BLOCKED**. Doctor reports `brave_key=absent`. Paid usage was not enabled.

Benchmark-source heuristics run at `web_search` / `web_fetch` / `web_download`. They are substring/host checks, not a complete contamination proof. Official answers are not given to the model.

## 4. Attachments and tools

Ingest suffixes: png, mp3, py, xlsx, plus the previous document types. Per-format caps (png 4 MiB, mp3 20 MiB, py 512 KiB, xlsx 8 MiB). Magic/structure validation. Truncation is an error, not a silent clip.

Tools on the existing LangGraph registry: `excel_inspect`, `excel_read`, `excel_query`, `python_inspect`, `image_ask`, `audio_transcribe`. Visibility is filtered by workspace suffixes. Excel does not execute formulas. Python is AST/text only. `python_execute` stays blocked.

Local vision: **unavailable**. Installed Ollama tags have no vision family; `qwen3-coder:30b` is not used as a vision model. Candidate if approved later: `llava:7b` (~4 GiB).

Local audio: **unavailable**. `faster-whisper` / `whisper` not installed. Candidate: faster-whisper `small` (~500 MB, MIT). No download was requested or performed.

## 5. Live qualification (independently graded)

Profile digest matched.

| Suite | Result | File |
| --- | --- | --- |
| Compact multimodal | **6/6** | `evals/results/sprint-04.1-multimodal-qwen3-coder-30b.json` |
| Financial | artifact values correct; row **fail** (source-evidence / `budget_exceeded`) | `evals/results/sprint-04.1-financial-qwen3-coder-30b.json` |
| Browser `browser-extract-code` | **pass** (`Northwind-42`) | `evals/results/sprint-04.1-browser-extract-qwen3-coder-30b.json` |

Multimodal breakdown: Wikipedia `Au`; Python creator; Excel qty sum `10`; Python const `42`; image and audio finished `capability_unavailable` (unsupported grader pass — ingestion is not understanding).

## 6. Official 20-task assessment

New immutable run (fingerprint `3049c5f828c0f630…`):

`~/.local/share/virtual-insanity/gaia/runs/20261214T152421Z-3049c5f8/`

Frozen budgets: 16 steps / 16 model calls / 16 tool calls / 24 HTTP / 240 s. Not raised after seeing answers. Combined `--submit` is disabled.

| Metric | Count |
| --- | --- |
| Ingested tasks | 20 |
| Supported attachments | 0 |
| Executed tasks | 15 |
| Nonempty generated answers | **7** |
| Attachment-blocked | 5 |
| Empty / recovery / insufficient | remainder of 15 |
| Scoring POST | not invoked |

Answer coverage **7/20** is below the 16 nonempty target. It is not a score.

Scoring-service `GET /files/{task_id}` returned HTTP 404 `No file path associated with task_id` for all five course attachments (png, 2×mp3, py, xlsx). Those tasks were classified `attachment_blocked` and were not run without their inputs.

Submit-only against the immutable preview printed fingerprint, task count 20, coverage 7, and refused POST without `--approve`.

## 7. Space / publication

- `make stage-hf-space` stages README.md + app.py at package root from `spaces/`
- Nonempty staging directories are rejected
- Model-repo `make push-hf` is labeled as not a Space
- License still pending owner approval
- No publish, no tunnel, no hosted Ollama claim

## 8. Quality gates

`ruff`, `mypy`, `pytest` (1 skipped), `vi-agent doctor`, dry-run Hello World, `evals/run_programmatic.py` (failed: 0) after unsetting leftover profile env vars.

## 9. Remaining gaps

- Brave key absent
- No local vision or transcription engine
- Official attachment API 404 on this date
- Official nonempty coverage 7/20
- Financial live row still fails evidence grounding under the default 12-step benchmark override
- No official score

## 10. Git state

Working tree on `sprint/04.1-multimodal-research`, uncommitted. No remotes were pushed.
