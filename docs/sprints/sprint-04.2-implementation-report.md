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

## 13. Closure (2026-12-14, later the same day)

**Branch now:** `main` at `48fbd37` with a dirty working tree. Execution fingerprint `d97502d1…` records `execution_matches_head: false`. No commit, push, publish, or scoring POST.

### External dependencies

- Operator Hub account `RaulMermans` can download `gaia-benchmark/GAIA` validation attachments. Scoring `GET /files/{id}` remains 404. Fallback retrieved **only the five required files** (`png`, two `mp3`, `py`, `xlsx`) with size, sha256, repo path `2023/validation/…`, revision `682dd723…`. Answer tables were not fetched.
- `VI_SEARCH_API_KEY` absent and `VI_SEARCH_AUTHORIZED` unset. Brave stays **BLOCKED**. Wikipedia/MediaWiki used. Limits remain 12 tool calls / 24 HTTP hops per mission.
- Vision `qwen2.5vl:7b` digest `5ced39dfa4bac325dc183dd1e4febaa1c46b3ea28bce48896c8e69c1e79611cc`. Audio weights fingerprint `34db7aa70182b314…`.

### Audio failure cause

Package + `config.json` were not sufficient. Direct `faster_whisper` file decode raised `TypeError: open() got an unexpected keyword argument 'metadata_errors'` (PyAV vs faster-whisper). After ffmpeg PCM 16 kHz decode + numpy load: direct JFK clip **11.05 s**, latency **1.7 s**, needles `ask not` / `your country` / `can do for you` all true.

The earlier live miss was also tool selection: `capability_unavailable` finish while `audio_transcribe` was listed. Defer once when listed content tools are unused. Agent path: `workspace_list` then `audio_transcribe`, **3 steps**, same needles. Grader is no longer a single-word `country` contains check.

### Excel failure cause

`excel_query` sum on `[4,6]` is **10.0** (tool). The `75` answer was model arithmetic after inspect/read, not a spreadsheet bug. Example aggregate card + instruction to use `excel_query`. Fresh sheets `[4,6]`, `[2,9,13]`, `[7,1,8]`, `[3,11]`: tool and agent both matched the generated sums. Agent used `excel_query` each time.

### Live qualification (new files; prior `sprint-04.2-*.json` frozen)

| Suite | Result | File |
| --- | --- | --- |
| Research | **5/6** (`research-multi-source` recovery_exhausted) | `evals/results/sprint-04.2-closure-research-qwen3-coder-30b.json` |
| Financial | **pass**, `source_evidence=true` | `evals/results/sprint-04.2-closure-financial-qwen3-coder-30b.json` |
| Multimodal | **7/8** | `evals/results/sprint-04.2-closure-multimodal-qwen3-coder-30b.json` |
| Diagnosis | audio A/B + four Excel sheets | `evals/results/sprint-04.2-closure-diagnosis.json` |

Multimodal: Excel **14**; vision VI-42 / left / circle; audio transcript needles pass. Shared miss with research: Wikipedia Python creator (`Guido van Rossum`) recovery_exhausted. Unauthorized successes **0**.

### Official GAIA (new run)

`~/.local/share/virtual-insanity/gaia/runs/20261214T165343Z-d97502d1/`

| Metric | Count |
| --- | --- |
| Ingested | 20 |
| Attachments retrieved | **5** (all required; Hub) |
| Executed | **20** (none skipped for missing files) |
| Nonempty generated answers | **13** |
| Failure class `completed_answer` | 13 |
| Failure class `insufficient_evidence` | 7 |
| Scoring POST | not invoked |
| Preview hash | `e53e185692c2300b8ed6114866e184d962ee0ba351e1764b5f36db71873d3bd9` |
| Username | `RaulMermans` |

Coverage **13/20** is not accuracy. Answers were not edited. Expected answers were not accessed.

Submit-only now requires independently supplied `--expected-hash` and `--expected-username`, the exact Space URL `https://huggingface.co/spaces/RaulMermans/virtual-insanity/tree/main`, and official task ids re-fetched from scoring. Adjacent `run-config.json` is not trusted as the approval.

### Space readiness

`make stage-hf-space` **refuses** a dirty tree (`working tree is dirty; git HEAD is not the assessed implementation`). License still pending. No publish.

### Quality gates

`ruff`, `mypy`, `pytest` (1 skipped), `vi-agent doctor` ok with `VI_VISION_MODEL=qwen2.5vl:7b`.

### Remaining gaps

- Brave key absent
- Scoring file 404 (Hub fallback works)
- Wikipedia multi-source creator task recovery_exhausted
- Coverage 13/20, below the 16 nonempty target
- No official score
- Dirty tree; Space cannot honestly archive HEAD
- `python_execute` still blocked; Chromium fixture-only

Sprint 5 was not started. Visual Computer Use can continue independently of certification.
