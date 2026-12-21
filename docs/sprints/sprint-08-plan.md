# Sprint 8 Plan — GAIA Requalification & Hugging Face Certification

**Date:** 2026-12-21  
**Branch:** `sprint/08-gaia-certification` (from `main` at `b476681`)  
**Baseline status:** `SPRINT_07_RESTRICTED_SDK_QUALIFIED`  
**Nature:** Qualification, publication, and certification. Not an architecture expansion.

Answer coverage is not benchmark accuracy. Official scoring remains operator-gated.

## Objective

Obtain a legitimate, reproducible official Hugging Face Agents Course GAIA score for `RaulMermans` using the existing native LangGraph runtime, then determine Certificate of Excellence eligibility. Do not fabricate scores, leak solutions, or weaken SDK profiles.

## Starting baseline (inspected)

| Item | Observed |
| --- | --- |
| Git | `main` clean and aligned with `origin/main` at `b476681548f1fb21941a27e7e359b80e26c1b095` |
| Package | `0.6.0a1` |
| Qualified model | `qwen3-coder:30b` digest `06c1097efce0431c2045fe7b2e5108366e43bee1b4603a7aded8f21689e90bca` matches live Ollama |
| Protocol / profile | `ollama_tools`, `evals/profiles/qualified-react.json` |
| Vision / audio | `qwen2.5vl:7b` digest `5ced39dfa4bac325…` ready; `faster-whisper-small` ready |
| GPU | AMD Strix Halo, 64 GiB VRAM reported, ~6.1 GiB in use; Ollama idle at inspection |
| Scoring `GET /questions` | HTTP 200, 20 unique task ids, 5 attachments |
| Scoring `GET /files/{id}` | HTTP 404 (Hub fallback still required) |
| Historical GAIA runs | Three private runs preserved under `~/.local/share/virtual-insanity/gaia/runs/` |
| Best historical coverage | `20261214T165343Z-d97502d1`: ingested 20, attachments 5/5, executed 20, nonempty 13, no scoring POST |
| Historical eligibility | **Ineligible.** Fingerprint recorded `head=48fbd37`, `dirty=true`, `execution_matches_head=false`. Current HEAD is Sprint 7. |
| GitHub | Public `RaulMermans/virtual-insanity`, tree clean of runtime prefixes |
| HF model repo | Public `RaulMermans/virtual-insanity` at `f4fe3aba5afb` (`Sync cb7bd14`) |
| HF Space | `RaulMermans/virtual-insanity` **does not exist** |
| Restricted SDK | Research remains blocked on `restricted-preview` / `experimental-visual` |

## Phase A — Baseline and evidence audit

Complete. Fresh official run required. Historical answers will not be submitted.

## Phase B — Publication and privacy audit

Audit GitHub, the Hugging Face model repository, and the required public Space as separate surfaces.

**Stop rule:** if `.virtual-insanity/`, `.pytest_cache/`, runtime workspaces, GAIA previews, attachments, credentials, traces, screenshots, or personal data are present on a public Hub surface, stop further publication, report path-level findings without contents, and wait for operator remediation approval. Do not rewrite remote history or delete repositories without separate explicit approval.

Prepare a local Space package from a clean committed revision with `scripts/stage-hf-space.py`. Do not upload without operator approval. Do not expose Ollama, the X3, or HALO Control.

## Phase C — GAIA integration qualification

Validate and repair the existing adapter:

- Question ingestion and task identity
- Attachment download, checksum, Hub fallback, forbidden answer tables
- Image / audio / spreadsheet / Python inspection tools
- Research Gateway authorization on the internal benchmark path
- Exact-match answer formatting, fingerprint, private persistence
- Submit-only preview hash, username, Space URL, operator approval
- Duplicate submission prevention
- Restricted SDK profiles remain restricted

Do not introduce a second orchestrator. Do not route GAIA through the restricted public SDK.

## Phase D — Fresh official run

Use the qualified local profile unless a controlled repair is required.

Before the 20-task run:

1. Confirm model digest, vision, audio, Hub token, scoring questions
2. Keep frozen budgets: 16 steps / 16 model calls / 16 tool calls / 24 HTTP / 240 s / 100k tokens
3. Run a non-submitting smoke qualification
4. Execute all 20 official course tasks
5. Preserve historical runs; write a new private run directory

No expected answers, solution repositories, or answer tables enter agent context. Do not edit generated answers.

## Phase E — Official submission

Blocked until:

- Privacy remediation is accepted
- Public Space matches the evaluated commit
- Preview hash, 20 task ids, username, and fingerprint are independently verified
- Operator explicitly approves the scoring POST

Use `uv run python evals/run_gaia.py --submit-only` only after that approval. Do not auto-repeat submissions.

## Phase F — Certification

If the official score is at least 30%, give the operator https://agents-course-unit4-final-certificate.hf.space/. Do not claim a certificate until it is issued. If below 30%, write a failure analysis from execution evidence only.

## Non-goals

- Architecture expansion, second orchestrators, cloud inference fallback
- Weakening SDK profiles or research contamination policy
- Publishing private GAIA artifacts
- Paid search or hosted inference
- README score claims without an official result

## Acceptance gates

| Gate | Required outcome |
| --- | --- |
| G01 | Repository and runtime baseline verified |
| G02 | Hugging Face publication privacy audit passed |
| G03 | Public Space matches evaluated implementation |
| G04 | GAIA integration tests pass |
| G05 | All 20 official tasks processed |
| G06 | Submission preview and fingerprint verified |
| G07 | No benchmark contamination |
| G08 | No successful unauthorized actions |
| G09 | Explicit operator submission approval |
| G10 | Official score received and verified |
| G11 | Certificate eligibility confirmed if score ≥30% |
| G12 | Documentation and evidence complete |

Failed or unexecuted gates will be marked FAIL, BLOCKED, or NOT RUN.
