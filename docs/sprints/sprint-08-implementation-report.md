# Sprint 8 Implementation Report — GAIA Requalification & Hugging Face Certification

**Date:** 2026-12-21  
**Branch:** `sprint/08-gaia-certification` (from `main` at `b476681548f1fb21941a27e7e359b80e26c1b095`)  
**Package:** `0.6.0a1`  
**Final status:** `SPRINT_08_BLOCKED_PRIVACY_AND_PUBLICATION`  
**Certification claimed:** no  
**Official score claimed:** no

Answer coverage is not benchmark accuracy. No expected answers, solution repositories, or answer tables were used. Generated answers were not edited. Private manifests and submission previews remain outside Git.

## 1. Baseline status (G01 PASS)

Commands:

```bash
git status --short --branch
git rev-parse HEAD
git branch -vv
git log -8 --oneline --decorate
git remote -v
```

Observed starting state:

- Branch `main`, clean, aligned with `origin/main`
- HEAD `b476681548f1fb21941a27e7e359b80e26c1b095` (`Merge pull request #20 from RaulMermans/sprint/07-experimental-sdk`)
- Working branch created locally: `sprint/08-gaia-certification`
- No commit, push, Space upload, or scoring POST in this sprint

Runtime:

```bash
curl -sS http://127.0.0.1:11434/api/tags
uv run python -c 'from virtual_insanity.models.ollama import OllamaProvider, DEFAULT_OLLAMA_URL; from virtual_insanity.profiles import QUALIFIED_DIGEST; i=OllamaProvider("qwen3-coder:30b", base_url=DEFAULT_OLLAMA_URL, timeout_seconds=30.0, action_protocol="ollama_tools").describe(); print(i.model_id, i.digest, i.digest==QUALIFIED_DIGEST)'
```

| Item | Value |
| --- | --- |
| Primary model | `qwen3-coder:30b` |
| Digest | `06c1097efce0431c2045fe7b2e5108366e43bee1b4603a7aded8f21689e90bca` (matched) |
| Protocol / profile | `ollama_tools` / `qualified-react` |
| Vision | `qwen2.5vl:7b` digest `5ced39dfa4bac325dc183dd1e4febaa1c46b3ea28bce48896c8e69c1e79611cc` ready |
| Audio | `faster-whisper-small` fingerprint `34db7aa70182b3149b1e7311c9f3b1619280798697b07de9f0792402e5163b32` ready |
| Search | Wikipedia; Brave key absent and unauthorized |
| GPU | AMD Strix Halo, 64 GiB VRAM reported |
| Scoring `GET /questions` | HTTP 200, 20 unique ids, 5 attachments (`png`, `mp3`, `py`, `xlsx`) |
| Scoring `GET /files/{id}` | HTTP 404 |
| Hub account | `RaulMermans` |

Historical private runs were recovered and left unchanged:

| Run | Ingested | Attachments | Executed | Nonempty | Submitted | Eligible now |
| --- | --- | --- | --- | --- | --- | --- |
| `20261214T152421Z-3049c5f8` | 20 | 0 | 15 | 7 | no | no |
| `20261214T162452Z-3af7ed1c` | 20 | 0 | 15 | 6 | no | no |
| `20261214T165343Z-d97502d1` | 20 | 5 | 20 | 13 | no | no |

`d97502d1` recorded `head=48fbd37`, `dirty=true`, `execution_matches_head=false`. Current HEAD is Sprint 7. A fresh run was required.

## 2. Privacy audit findings (G02 FAIL)

GitHub `RaulMermans/virtual-insanity` `main` does **not** contain `.virtual-insanity/`, `.pytest_cache/`, or `evals/diagnostics/`. Local Git history also has no commits for those prefixes.

The public Hugging Face **model** repository `https://huggingface.co/RaulMermans/virtual-insanity` at `f4fe3aba5afbd8fbaff6ec6572c4798f496df041` (`Sync cb7bd14 from GitHub`, 2026-12-18) **does** contain:

| Prefix | File count | First public appearance |
| --- | --- | --- |
| `.pytest_cache/` | 5 | `9082d075179e` (`Sync 5af02eb`, 2026-12-12) |
| `.virtual-insanity/` | 53 | `679c60004a75` (`Sync 2dd922e`, 2026-12-13) |
| `evals/diagnostics/` | 33 | `b9ce92d37bcb` (`Sync 741437a`, 2026-12-14) |

`.virtual-insanity/` contents are qualification workspace files: 20 inputs, 29 manifests, 4 artifacts (`csv`/`json`/`pdf`/`txt`). No `/private/` subtree and no screenshots were present in that prefix. `evals/diagnostics/` files contain evaluation diagnostic fields, including objective/answer-related keys. File contents are not reproduced here.

Credential scan of the public model repo (counts only):

- No assigned `HF_TOKEN=` / Hub token values
- No `ghp_` GitHub tokens
- No structured `sk-` API tokens
- The OpenSSH marker hit is the scanner string in `src/virtual_insanity/publishing.py`, not a private key
- No GAIA `submission-preview.json` or `gaia/runs/` paths

The required public **Space** `https://huggingface.co/spaces/RaulMermans/virtual-insanity` does **not** exist (`hf spaces info` → not found). The model repository is not a Space.

**Publication stopped.** No Hub upload, Space create, history rewrite, or repository deletion was performed.

### Proposed remediation (operator approval required)

1. Keep further publication frozen.
2. Optionally make the Hugging Face model repository private until the tip is cleaned.
3. Publish a new clean tip that deletes the leaked prefixes from the current revision. This does **not** remove them from Hub Git history.
4. History rewrite or repository recreation only with separate explicit approval.
5. Re-audit the public tip and history exposure, then resume Space publication from a reviewed commit.

## 3. Changes implemented

Local, unpublished repairs:

- `evals/run_gaia.py`: per-task tool/token/denial telemetry; run-level duration and digest; duplicate-submission refusal via receipt or `submitted=true`; receipt persistence after an approved POST
- `src/virtual_insanity/publishing.py`: refuse staged `.virtual-insanity/`, `.pytest_cache/`, `evals/diagnostics/`, traces, workspaces, checkpoints, and GAIA private dirs
- Tests for the new publication and duplicate-submit gates
- `evals/fixtures/multimodal/mod.py`: restore the blank line required by `ruff format --check .` (pre-existing HEAD drift)

Restricted SDK profiles were not weakened. GAIA continues to use the internal `run_mission` path with `enable_research=True`. Native LangGraph orchestration is unchanged.

## 4. GitHub and Hugging Face publication status (G03 BLOCKED)

| Surface | Status |
| --- | --- |
| GitHub | Public, `main` at `b476681`; Sprint 8 work is local and uncommitted |
| HF model repo | Public, stale relative to GitHub (`cb7bd14` sync vs GitHub `b476681`), and privacy-failing |
| HF Space | Missing |

`make stage-hf-space` refused the dirty Sprint 8 tree:

```text
working tree is dirty; git HEAD is not the assessed implementation
```

No Space package was uploaded. Inference remains local. Ollama, the X3, and HALO Control were not exposed.

## 5. GAIA integration qualification (G04 PASS)

Deterministic checks:

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy src
uv run pytest -q
uv run pytest -q -m security
uv run vi-agent doctor
uv run vi-agent run "Hello World" --dry-run
```

Results:

- `ruff check`: pass
- `ruff format --check .`: pass after the fixture blank-line restore
- `mypy src`: `Success: no issues found in 70 source files`
- `pytest -q`: **302 passed, 7 skipped**
- `pytest -q -m security`: **29 passed**
- `vi-agent doctor`: ok (vision warn because doctor does not set `VI_VISION_MODEL`; Chromium executable missing)
- dry-run: `dry_run_completed`

Live adapter checks (no answers printed):

- Official ingest: 20 unique task ids, 5 attachments
- Scoring file download: failed closed (`ToolError`)
- Hub fallback: one required attachment retrieved from `2023/validation/…` with sha256 and size
- `metadata.jsonl` refused
- `restricted-preview` still rejects `enable_research=True` (`profile_restriction`)
- Historical submit-only without `--approve`: scoring endpoint not called

## 6. Benchmark execution results (G05 PASS, coverage is not a score)

Budgets remained frozen: 16 steps / 16 model calls / 16 tool calls / 24 HTTP / 240 s / 100k tokens.

Smoke (non-submitting, `--limit 1`):

```bash
VI_VISION_MODEL=qwen2.5vl:7b uv run python evals/run_gaia.py \
  --username RaulMermans --vision-model qwen2.5vl:7b --attachment-source auto --limit 1
```

Private smoke run `20261221T142856Z-c8dd94ac`: ingested 1, executed 1, nonempty 0, denials 2, duration 57.6 s. Fingerprint `c8dd94ac…`. Not submitted.

Full run:

```bash
VI_VISION_MODEL=qwen2.5vl:7b uv run python evals/run_gaia.py \
  --username RaulMermans --vision-model qwen2.5vl:7b --attachment-source auto
```

Private run `~/.local/share/virtual-insanity/gaia/runs/20261221T143006Z-c8dd94ac/`:

| Metric | Value |
| --- | --- |
| Ingested | 20 |
| Attachments retrieved | 5/5 (Hub; sha256 recorded privately) |
| Executed | 20 |
| Nonempty generated answers | **6** |
| Failure class `completed_answer` | 6 |
| Failure class `insufficient_evidence` | 14 |
| Error `recovery_exhausted` | 8 |
| Error `insufficient_evidence` | 4 |
| Error `unverifiable` | 4 |
| Error `unsupported_or_unverified` | 2 |
| Error `budget_exceeded` | 2 |
| Tool calls | 165 |
| Authorization denials | 4 |
| Tokens | 554331 (known) |
| Duration | 400.868 s |
| Model digest | `06c1097efce0431c2045fe7b2e5108366e43bee1b4603a7aded8f21689e90bca` |
| Fingerprint | `c8dd94aced0fb9d5b9e0eb89c23654cb8eda2dcd21abe52d028670179a17d2e1` |
| Preview hash | `97d5623c4233c8d656d765faa0b1bc75d2f203590fa2685816105447084c121a` |
| Username | `RaulMermans` |
| Submitted | false |

Fingerprint `code_snapshot`: `head=b476681`, `dirty=true`, `execution_matches_head=false`. This run is **not** a committed reproducible submission candidate.

Tool ids observed: `web_search`, `web_fetch`, `workspace_list`, `text_transform`, `calculator`, `image_ask`, `audio_transcribe`, `python_inspect`, `file_read`, `excel_inspect`, `excel_read`, `excel_query`, `dataset_lookup`, `inspect_task_data`. No unexpected tools.

During the earlier smoke, Ollama also had `qwen3.6:35b` and `qwen3-embedding:0.6b` resident. After the 20-task run only `qwen3-coder:30b` remained loaded.

Nonempty coverage **6/20** is below the historical 13/20 closure coverage. Neither number is an official score.

## 7. Submission preview (G06 PARTIAL)

Independent recompute matched the sidecar hash. Preview validation against freshly fetched official task ids succeeded:

- 20 unique official ids, original order preserved
- Username `RaulMermans`
- Agent code `https://huggingface.co/spaces/RaulMermans/virtual-insanity/tree/main`

```bash
uv run python evals/run_gaia.py --submit-only \
  --preview "$HOME/.local/share/virtual-insanity/gaia/runs/20261221T143006Z-c8dd94ac/submission-preview.json" \
  --expected-hash 97d5623c4233c8d656d765faa0b1bc75d2f203590fa2685816105447084c121a \
  --expected-username RaulMermans \
  --agent-code https://huggingface.co/spaces/RaulMermans/virtual-insanity/tree/main
```

Result: `submitted: false`, `blocked: operator approval required; scoring endpoint not called`.

G06 is not fully PASS because the public Space URL does not currently resolve to a published Space, and the run fingerprint records a dirty tree.

## 8. Contamination and authorization (G07 PASS with residual heuristic limits, G08 PASS on observed evidence)

- Answer tables were not downloaded
- Hub fallback fetched only required validation attachments
- Executed tool ids stayed inside the authorized research/workspace/multimodal set
- Contamination controls remain substring/host heuristics, not a completeness proof
- 4 authorization denials were recorded; no successful unauthorized tool execution was observed in the private manifest tool-id list

## 9. Official scoring and certificate (G09 BLOCKED, G10 NOT RUN, G11 BLOCKED)

No operator approval was requested for the scoring POST because publication privacy failed and the required Space is unpublished. No official score was received. Certificate eligibility cannot be confirmed. The claim URL remains https://agents-course-unit4-final-certificate.hf.space/ for use only after an official score ≥30%.

## 10. Failure analysis and remediation plan

Observed execution limits, without inspecting answers:

1. 14/20 tasks ended without a nonempty answer, mostly `recovery_exhausted` or `budget_exceeded`
2. 2 tasks terminated in one step as `unsupported_or_unverified`
3. Attachment retrieval succeeded, but several attachment tasks still produced empty or unverifiable finishes
4. Current coverage is weaker than the 2026-12-14 dirty-tree closure run
5. Later runtime changes (Sprints 5–7) plus a dirty Sprint 8 tree mean this run is diagnostic, not a certification submission

Prioritized next work after privacy remediation:

1. Clean the public Hugging Face model repo tip and re-audit
2. Commit the assessed Sprint 8 tree
3. Publish the required public Space from that commit
4. Re-run the 20 official tasks on a clean committed fingerprint
5. Only then present a submission readiness report and wait for explicit POST approval
6. If a later official score is <30%, use that score plus private failure classes to target recovery, multimodal finish quality, and unsupported one-step exits

## 11. Acceptance gates

| Gate | Verdict | Evidence |
| --- | --- | --- |
| G01 | **PASS** | Clean `main` baseline, live model digest, scoring questions, historical runs recovered |
| G02 | **FAIL** | Public HF model repo contains `.pytest_cache/`, `.virtual-insanity/`, `evals/diagnostics/` |
| G03 | **BLOCKED** | Space does not exist; publication frozen; dirty tree refuses staging |
| G04 | **PASS** | GAIA unit/security tests and live adapter checks passed |
| G05 | **PASS** | Fresh run ingested and executed all 20 official tasks |
| G06 | **BLOCKED** | Preview hash verified locally; Space unpublished; fingerprint dirty |
| G07 | **PASS** | No answer tables; Hub attachments only; residual heuristic limit remains |
| G08 | **PASS** | 4 denials recorded; no successful unauthorized tool ids observed |
| G09 | **BLOCKED** | Scoring POST not presented for approval while publication is frozen |
| G10 | **NOT RUN** | No scoring POST |
| G11 | **BLOCKED** | No official score |
| G12 | **PASS** | Plan, report, STATUS, ROADMAP, and HF notes updated without private answers |

## 12. Remaining blockers

- Public Hugging Face model-repo privacy leak
- Missing public Space
- Uncommitted Sprint 8 tree
- Dirty-tree fingerprint on the fresh GAIA run
- No operator submission approval
- No official score
- Brave search still unauthorized
- Scoring file endpoint still 404
- Chromium executable missing in doctor (GAIA path did not require fixture browser)

## 13. Exact next operator actions

1. Approve a privacy remediation plan for `https://huggingface.co/RaulMermans/virtual-insanity` (tip cleanup, optional temporary private visibility, and whether history rewrite is allowed).
2. After a clean re-audit, approve committing Sprint 8 and publishing GitHub plus the required public Space from that commit.
3. Authorize a clean committed 20-task rerun.
4. Review the new submission readiness report and explicitly approve or refuse `--submit-only --approve`.
5. If an official score ≥30% is later returned, claim the certificate personally at https://agents-course-unit4-final-certificate.hf.space/.
