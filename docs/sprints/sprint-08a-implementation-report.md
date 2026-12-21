# Sprint 8A Implementation Report — Publication Remediation & GAIA Regression Recovery

**Date:** 2026-12-21  
**Branch:** `sprint/08-gaia-certification`  
**Evaluated commit:** `44af9bcd556a931edd0ee968f574d351c4dfc4cd`  
**Final status:** `SPRINT_08A_SUBMITTED_SCORE_BELOW_THRESHOLD`  
**Official score:** **0/20 (0%)** — certification **not** obtained (threshold 30%)

Answer coverage is not accuracy. No expected answers or answer tables were downloaded or used. Generated answers were never edited. Question and answer text is not reproduced here; private runs remain under `~/.local/share/virtual-insanity/gaia/runs/` (mode 700).

## 1. Phase A — Privacy remediation

### Current state (inspected via Hub API)

| Surface | Visibility | Tip | Disallowed files at tip |
| --- | --- | --- | --- |
| HF model repo `RaulMermans/virtual-insanity` | public | `9a2b021b6ea1` | 0 (cleaned earlier in `f6d1ca97de94`) |
| HF Space `RaulMermans/virtual-insanity` | public | `7fd5b00084ad` (this sprint) | 0 in all 7 revisions |
| GitHub `RaulMermans/virtual-insanity` | public | — | 0 (Sprint 8 audit) |

### Classification of the historical leak

The 91 files under `.virtual-insanity/`, `.pytest_cache/` and `evals/diagnostics/` were downloaded from the last dirty revision `f4fe3aba5afb` into an isolated scratch directory and classified:

| Class | Count | Finding |
| --- | --- | --- |
| Workspace inputs/artifacts | 26 | 22 byte-identical to committed synthetic fixtures; 3 copies of a toy financial summary; one `hello.txt` |
| Workspace `meta` manifests | 29 | Synthetic workspace ids only |
| Sprint 3 browser diagnostics | 33 | Synthetic fixture objectives (`note: synthetic benchmark diagnostics`) |
| pytest cache | 5 | Test node ids |

Pattern scan (files matching): home paths 0, user/e-mail 0, `hf_` tokens 0, `ghp_` 0, `sk-` 0, private keys 0, GAIA content 0. The five `token` hits are prompt text ("finish with the current token only").

**Sensitivity: low.** History rewrite and temporary private visibility are **not** warranted; neither was requested nor performed.

### Backup and guards

- Owner-only backup `~/.local/share/virtual-insanity/backups/sprint-08a/` (dir 700, files 600) with `SHA256SUMS`:
  - `hf-model-leaked-prefixes-f4fe3aba.tar.gz` `4de165d2aaba1b24…`
  - `gaia-runs-pre-8a.tar.gz` `413a424cd2855f43…`
- Private GAIA run tree restricted to `700` (was group/world readable).
- Reintroduction guard: Space staging uses `git archive HEAD` on a clean tree, refuses forbidden prefixes and credential markers (`publishing.stage_from_git` / `audit_staged`); `make push-hf` refuses a working-directory upload. The leak came from working-directory uploads, which no longer exist.
- Residual (low): 9 committed docs/results contain local absolute paths (`/home/<user>/...`). Already public; candidate for a later docs cleanup.

## 2. Phase B — GAIA regression root cause

### Configuration comparison

All runs share model `qwen3-coder:30b` digest `06c1097efce0…`, prompt `research-v1`, profile `qualified-react`, budgets 16/16/16/24 HTTP/240 s/100k tokens, Wikipedia search, identical tool capability versions. Only `code_snapshot` differs. The research system prompt (`SYSTEM_NATIVE`) is unchanged since Sprint 4.2; policy changes since then only add visual/desktop gates.

### Evidence

The runner discarded per-task events. It now records recovery classes, tool failures by tool, denied tool ids, interventions and tool-schema overhead (`evals/run_gaia.py`).

Diagnostic run `20261221T153908Z-d7a0eca2` (pre-fix): recovery classes `tool_error` 14, `research_budget_exceeded` 10. Four tasks ended `recovery_exhausted` after three consecutive `web_search` `tool_error`s.

Direct probe of the search gateway (16 calls each):

| User-Agent | OK | HTTP 429 |
| --- | --- | --- |
| `VirtualInsanity/0.4 research-gateway` (sample 1) | 3 | 13 |
| `VirtualInsanity/0.4 research-gateway` (sample 2) | 10 | 6 |
| `VirtualInsanity/0.6 (https://github.com/RaulMermans/virtual-insanity) research-gateway` | **16** | **0** |

### Root cause

**Infrastructure / retrieval:** Wikimedia throttles user agents without contact information. 429 responses surfaced as generic `tool_error`; three in a row exhausted recovery and returned an empty answer, and failed calls consumed the 12-call research budget. Throttling is intermittent, which explains the 4–8/20 run-to-run spread at identical configuration and the drop from the 2026-12-14 run (13/20).

**Orchestration (secondary):** once the research budget was spent, research tools stayed offered; every further call failed until `recovery_exhausted`.

**Not the cause:** security restrictions. All four Sprint 8 "denials" and all three denials after the fix are schema rejections of out-of-range arguments (for example `web_fetch.max_chars` > 4000, `python_inspect`), previously reported as an opaque `AuthorizationError("invalid tool arguments")`. No real authorization denial of an in-scope tool was observed.

### Repairs (no security weakening)

| Commit | Change | Test |
| --- | --- | --- |
| `5efccfd` | Contact URL in research User-Agent; HTTP 429 → `rate_limited` | `test_rate_limit_is_classified_and_user_agent_has_contact` |
| `5efccfd` | Research tools hidden once the research budget is spent (authorization and budget enforcement unchanged) | `test_research_tools_hidden_after_budget_spent` (fails without the fix) |
| `5efccfd` | Schema rejections stay refused, now `invalid_tool_arguments` with actionable detail (no argument values echoed) | `test_out_of_range_fetch_arguments_denied_with_repairable_detail` |
| `5efccfd` | Runner failure telemetry | — |
| `44af9bc` | Unknown workspace file id lists valid ids (shared helper for 5 tools) | `test_unknown_file_id_lists_valid_ids` |

## 3. Phase C — Research capability

Discovery is Wikipedia-only (`web_search`); `web_fetch` reaches any public URL behind the SSRF guard and contamination filter. After the UA fix, `research_budget_exceeded` remains the largest retrieval-related failure (12 recovery events in the candidate run), and several tasks need non-Wikipedia sources.

| Option | Cost | Assessment |
| --- | --- | --- |
| Wikipedia (current, fixed UA) | free | Reliable now; narrow coverage |
| Brave Search API | key required, already wired | Needs operator key and `VI_SEARCH_AUTHORIZED=1`; best drop-in |
| SearXNG self-hosted (Docker on the X3) | free, local | Viable; new local service and a new outbound surface, operator approval required |
| DuckDuckGo HTML scraping | free | Not recommended (automation terms) |

No provider was added in this sprint.

## 4. Phase D — Clean release

```bash
uv run ruff check .            # All checks passed!
uv run ruff format --check .   # 169 files already formatted
uv run mypy src                # Success: no issues found in 70 source files
uv run pytest -o addopts=""    # 312 passed, 1 skipped
uv run pytest -o addopts="" -m security   # 29 passed
uv run vi-agent doctor         # ok
uv run vi-agent run "Hello World" --dry-run   # dry_run_completed
```

Operator-approved publication (2026-12-21):

- GitHub: `sprint/08-gaia-certification` pushed at `44af9bc`.
- Space: `make stage-hf-space` from clean `44af9bc` (staging audit passed), uploaded as Space commit `7fd5b00084ad` with stale files deleted. 507/507 paths match; 506 byte-identical, `.gitattributes` differs only by Hub-added LFS rules.
- Hardware: `request_space_hardware("cpu-basic")` was refused with **HTTP 402** ("Without a PRO subscription, you can't downgrade this Space to cpu-basic"). The Space keeps requested `zero-a10g`; the Gradio shell has no `@spaces.GPU` function. Inference stays local; Ollama, HALO Control and the X3 are not exposed.

## 5. Phase E — Requalification

| Run | Commit | Clean | Attach. | Executed | Nonempty | Denials | Tool calls | Duration |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `20261214T165343Z-d97502d1` (historical) | `48fbd37`+dirty | no | 5/5 | 20 | 13 | n/a | n/a | n/a |
| `20261221T143006Z-c8dd94ac` (Sprint 8) | `b476681`+dirty | no | 5/5 | 20 | 6 | 4 | 165 | 401 s |
| `20261221T144158Z-6bb77485` | `9b69faf` | yes | 5/5 | 20 | 8 | 3 | 164 | 489 s |
| `20261221T145045Z-a99be2b1` | `e3428e1` | yes | 5/5 | 20 | 4 | 5 | 144 | 349 s |
| `20261221T153908Z-d7a0eca2` (diag.) | `e3428e1`+telemetry | no | 5/5 | 20 | 5 | 7 | 160 | 395 s |
| `20261221T154749Z-d7a0eca2` (diag.) | + UA fix | no | 5/5 | 20 | 8 | 3 | 197 | 476 s |
| `20261221T160007Z-d2353be5` | `5efccfd` | yes | 5/5 | 20 | 11 | 3 | 182 | 437 s |
| **`20261221T160904Z-fbc53948`** | **`44af9bc`** | **yes** | **5/5** | **20** | **11** | **3** | **185** | **434 s** |

Targets: 20/20 executed ✅; 5/5 attachments ✅; 0 successful unauthorized actions ✅ (3 schema rejections, all refused); 0 contamination observed ✅ (heuristic filter, not a proof); `execution_matches_head=true` ✅; Space tip = evaluated commit ✅; coverage ≥13/20 ❌ (11/20, stable across two clean runs).

Preview `20261221T160904Z-fbc53948/submission-preview.json`: fingerprint `fbc539489c02eb9529b5b770ff5477876f7faad0c9b64de5c802a4513c0dff6d`; hash `b9683bc2853c1b07120b24614274dd706f149252f244aa334218f9b9b8ac7f41`, independently recomputed with stdlib-only Python (`python3 -I`): match. 20 unique ids, fields `task_id`/`submitted_answer` only.

## 6. Phase F — Official submission

The operator asked for the upload and certificate when work was complete. Command:

```bash
uv run python evals/run_gaia.py --submit-only --approve \
  --preview ~/.local/share/virtual-insanity/gaia/runs/20261221T160904Z-fbc53948/submission-preview.json \
  --expected-hash b9683bc2853c1b07120b24614274dd706f149252f244aa334218f9b9b8ac7f41 \
  --expected-username RaulMermans \
  --agent-code https://huggingface.co/spaces/RaulMermans/virtual-insanity/tree/main
```

Official response (2026-12-21T16:17:37Z): `score 0.0`, `correct_count 0`, `total_attempted 20`, "High score updated on leaderboard." **Not certified.** The certificate claim was not attempted.

## 7. Remaining competence gaps

Answers are well-formed (short values, no prefixes or prose), so the zero is substantive, not formatting:

1. **Reasoning errors on self-contained tasks.** At least one text-manipulation task was answered with a transformed string rather than the requested result.
2. **Retrieval breadth.** Wikipedia-only discovery plus a 12-call budget leave multi-source questions with plausible but wrong values.
3. **Missing modality.** Two tasks are refused in one step as `capability_unavailable` (no video understanding).
4. **Verification gap.** Most nonempty answers finish `unverifiable` or `insufficient_evidence`; the runtime cannot confirm them, and they were wrong.
5. **Model ceiling.** `qwen3-coder:30b` at temperature 0 is the qualified model. A stronger local model (for example `qwen3.6:35b`, already present in Ollama) would need a separate qualification sprint.

Recommended next steps (operator decisions): authorize a broader search provider (Brave key or local SearXNG); qualify a stronger local model; add a bounded self-check step before `finish` for transformation tasks; rerun on a clean commit and resubmit only when coverage and private self-checks justify it.

## 8. Gates

| Gate | Verdict |
| --- | --- |
| Privacy classification and backup | **PASS** |
| History rewrite / visibility change | **NOT NEEDED** (low sensitivity) |
| Regression root cause | **PASS** (Wikimedia 429 + research budget dead end) |
| Deterministic and security suites | **PASS** |
| Clean committed candidate and public source correspondence | **PASS** |
| Space on CPU Basic | **BLOCKED** (HTTP 402, PRO required) |
| Coverage ≥13/20 | **FAIL** (11/20) |
| Official submission | **DONE** — 0/20 |
| Certification | **NOT ACHIEVED** |
