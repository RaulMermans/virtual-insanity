# Sprint 4.2 implementation report

**Project:** Virtual Insanity 0.4.0  
**Maturity (evidence-backed):** Bounded LangGraph agent with research tools, fixture browser, Excel/Python inspection, local vision observation, and pinned local transcription when weights exist. Not a computer-use agent. Not GAIA-certified.  
**Date:** 2026-12-14  
**Branch:** `sprint/04.2-gaia-completion`  
**Commit:** none (no commit, push, publish, or scoring submit)

Engineering acceptance is separate from competence. Answer coverage is not accuracy.

## 1. Starting state

Sprint 4.1 evidence preserved. Qualified profile unchanged:

- Primary model: `qwen3-coder:30b`
- Digest: `06c1097efce0431c2045fe7b2e5108366e43bee1b4603a7aded8f21689e90bca` (matched live)
- Protocol: `ollama_tools`
- Strategy: `react`
- Continuity, progress recovery, working state: on

Private Sprint 4.1 GAIA run `~/.local/share/virtual-insanity/gaia/runs/20261214T152421Z-3049c5f8/` was not overwritten. Historical eval JSON was not rewritten.

## 2. Attachments

Official `GET /questions` still returns 20 tasks, five with files (suffixes png, mp3, py, xlsx). `GET /files/{task_id}` still returns HTTP 404.

Fallback uses `huggingface_hub` against `gaia-benchmark/GAIA`, prefix `2023/validation/{basename}` only. Metadata and answer tables are refused. The operator token is read from the local Hub token file and is never passed into agent state or traces.

Live Hub listing succeeds. Live Hub **download** returns **403 GatedRepoError**. The token reports `canReadGatedRepos`, but this dataset file is still gated until the operator accepts the dataset terms in the Hugging Face UI. Scoring remains the only official grader. No answer tables were downloaded.

## 3. Search

Wikipedia remains the default provider. `VI_SEARCH_API_KEY` is absent. Brave stays **BLOCKED** unless a key is present **and** `VI_SEARCH_AUTHORIZED=1`. Providers are not mixed in one search call.

Public-source research (Wikipedia plus RFC 791 fetch) independently graded **6/6** (`evals/results/sprint-04.2-research-qwen3-coder-30b.json`). Paid Brave usage was not enabled.

## 4. Vision

Approved specialized model: `qwen2.5vl:7b` (Ollama Q4_K_M, ~6.0 GB, Apache-2.0, capabilities include `vision`). Digest `5ced39dfa4bac325dc183dd1e4febaa1c46b3ea28bce48896c8e69c1e79611cc`. Loopback `ollama_json` only (no proxy, no redirects). `VI_VISION_MODEL` required. Coder tags rejected. Image pixels bounded. Image bytes are not written to default traces.

Live synthetic images (exact grader, not a trivial contains check):

| Task | Result |
| --- | --- |
| Printed token `VI-42` | pass |
| Red rectangle side `left` | pass |
| Filled shape `circle` | pass |

The primary agent model was not changed. Vision is an observation tool.

## 5. Audio

`faster-whisper` 1.2.1 with pinned Small weights at `~/.local/share/virtual-insanity/models/faster-whisper-small`, CPU INT8, `local_files_only=True`. Status distinguishes library / cached weights / ready. Duration is measured with ffprobe before transcription. Reported model id is `faster-whisper-small`, not detected language.

Valid speech MP3 fixture generated from the public Whisper JFK clip (not the placeholder ID3 stub). Live mission finished `capability_unavailable` (tool selection / finish), so transcription competence is **not** claimed. This is not speaker identification or music recognition.

## 6. Sprint 4.1 failure classes (private manifest, no task text)

| Class | Count |
| --- | --- |
| completed_answer | 7 |
| missing_attachment (scoring 404 / ToolError) | 5 |
| insufficient_evidence | 4 |
| recovery_exhausted | 4 |
| unverifiable | 5 |
| unsupported_or_unverified | 2 |

Counts are over the 20 rows (error field). No official questions or answers are exported.

Financial regression (qualified profile, unchanged grader): Sprint 4.1 had correct artifacts with `source_evidence=false` on `budget_exceeded`. `_result_from_state` now copies observation evidence refs when output omits them. Sprint 4.2 financial row **pass** (`source_evidence=true`) in `evals/results/sprint-04.2-financial-qwen3-coder-30b.json`. Budgets were not raised to force a pass.

## 7. Official 20-task assessment

New immutable run (fingerprint `3af7ed1c7a12cfc58faced71013b5ff34bd28999f0ffc70a671b5a5fc7dfb559`):

`~/.local/share/virtual-insanity/gaia/runs/20261214T162452Z-3af7ed1c/`

Frozen budgets unchanged: 16 steps / 16 model calls / 16 tool calls / 24 HTTP / 240 s. Preview hash `bdeee5cbfff604c3145bd384674c212aa2a04ada2668c213e78cdfa99541e087`. Username in preview `RaulMermans`. Submitted: **false**.

| Metric | Count |
| --- | --- |
| Ingested | 20 |
| Attachments retrieved | 0 |
| Executed | 15 |
| Nonempty generated answers | **6** |
| Attachment-blocked | 5 (`GatedRepoError`) |
| Scoring POST | not invoked |

Coverage **6/20** is below the 16 nonempty target. It is not a score. Answers were not edited. Expected answers were not accessed.

## 8. Submission integrity

Submit-only validates preview hash, username, unique task ids, task count 20, and a Hugging Face Space source URL. Combined execute-and-submit is still disabled. No official score is reported.

## 9. Space / publication

`make stage-hf-space` archives **git HEAD**, not the dirty tree. HEAD is still `de2b204` (pre-4.2). A public Space from current HEAD would not include this sprint’s code. Credential audit now ignores empty `.env.example` assignments. License still pending owner approval. No publish, no tunnel, no hosted Ollama.

## 10. Quality gates

`ruff`, `mypy`, `pytest` (1 skipped) after unsetting leftover profile env vars. `vi-agent doctor` ok (vision warn when `VI_VISION_MODEL` unset).

## 11. Remaining gaps

- Brave key absent; paid search not authorized
- GAIA Hub file download gated (403) after scoring 404
- Official nonempty coverage 6/20
- Live Excel qty-sum competence miss (`75` vs `10`) with tool evidence present
- Live audio mission did not use the ready transcriber
- No official score
- Uncommitted working tree; Space snapshot would be the last commit, not this work

## 12. Git state

Working tree on `sprint/04.2-gaia-completion`, uncommitted. No remotes were pushed. Sprint 5 was not started.
