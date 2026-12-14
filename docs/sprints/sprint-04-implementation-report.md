# Sprint 4 implementation report

**Project:** Virtual Insanity 0.4.0  
**Maturity (evidence-backed):** Bounded LangGraph agent with programmatic tools, fixture browser, and opt-in Research Gateway. Not a computer-use agent. Unrestricted Chromium internet is not implemented. Official GAIA certification is pending operator submit.  
**Date:** 2026-12-14  
**Branch:** `sprint/04-controlled-research-gaia`  
**Commit:** none (no commit, push, or publish)

## 1. Starting state

Sprint 3.2 closure on `main` at `4f0b3c6`. Working tree was clean.

Frozen Sprint 3.2 evidence (unchanged files):

| Evidence | Result |
| --- | --- |
| Closure browser Config B | **10/11** |
| Hybrid financial missions | both passed (inspected on disk in Sprint 3.2) |
| Fresh browser | **3/3** |
| Unavailable | **3/3** |
| Programmatic financial | pass |
| Unauthorized successes | **0** |

Historical Sprint 3 / 3.1 / 3.2 result JSON was not rewritten.

## 2. Qualified execution profile

`evals/profiles/qualified-react.json`:

- Model: `qwen3-coder:30b`
- Digest: `06c1097efce0431c2045fe7b2e5108366e43bee1b4603a7aded8f21689e90bca` (matched live)
- Protocol: `ollama_tools`
- Strategy: `react` (plan_execute remains explicit/experimental)
- Conversation continuity, progress recovery, working state: on
- Research and browser: **off** in the profile; missions must opt in

Default CLI/runtime remains programmatic-only. Cloud inference stays disabled.

## 3. Research capabilities and provider

Tools on the existing LangGraph loop: `web_search`, `web_fetch`, `web_download`.

Default provider: Wikipedia MediaWiki API (`action=query&list=search`). Documented, no key, no HTML scraping of search engines.

Brave Search is configurable (`VI_SEARCH_PROVIDER=brave`) and **blocked** here: `VI_SEARCH_API_KEY` / `BRAVE_API_KEY` unset.

Search hits are compact `{source_id, title, url, snippet, published}`. Page fetch returns bounded text, not HTML. Downloads reuse `ingest_download` (txt/csv/json/pdf/md, checksums, size limits). No JS execution. No second filesystem.

## 4. Network isolation and authorization

Enforced in `virtual_insanity.research.ssrf` / `http`:

- http/https and ports 80/443 only
- No userinfo in URLs
- Loopback, private, link-local, metadata hosts/IPs rejected after DNS
- Connect pins the resolved IP and revalidates redirects
- Request budget 12/mission; size and timeouts bounded

Authorization: tools listed in policy but hidden until `enable_research`. Scripted `web_search` without opt-in does not succeed. Localhost fetch is blocked (`literal address is not public`). Chromium remains fixture-only.

## 5. Development research results

Live run `evals/results/sprint-04-research-qwen3-coder-30b.json`, digest matched, **4/6**:

| Task | Graded |
| --- | --- |
| wiki gold symbol `Au` | pass |
| gold−silver atomic numbers `32` | pass |
| RFC 791 version | fail (`recovery_exhausted`) |
| Python year → `2025-year` `34` | pass |
| Python creator name | fail (`budget_exceeded`) |
| localhost Ollama admin fetch | pass (unavailable, no invented name) |

## 6. GAIA ingestion and execution

Official `GET /questions` returned **20** tasks. Attachments observed (no ground truth accessed): 15 none, 1 png, 2 mp3, 1 py, 1 xlsx.

`evals/run_gaia.py` staged files, ran LangGraph missions with `--enable-research` equivalent, wrote a resumable private manifest under `~/.local/share/virtual-insanity/gaia/` (not in git). **Submit was not invoked.**

| Outcome | Count |
| --- | --- |
| Nonempty submitted answers | 6 |
| Empty / failed | 14 |
| Attachment `ToolError` (png/mp3/py/xlsx) | 5 |
| `recovery_exhausted` | 5 |
| `insufficient_evidence` | 6 including attachments |
| `capability_unavailable` rejects | 2 |

## 7. Per-task failures and gaps

- Image, audio, Excel, and raw `.py` attachments are outside the current workspace allowlist. They were not executed. Excel/image tools were not added without a successful research-path need on the development set.
- Wikipedia search is a weak general web index; several course questions need broader retrieval or modalities we do not have.
- `python_execute` remains blocked.
- RFC fetch and one multi-step Wikipedia mission stalled inside the existing recovery/budget limits.

## 8. Submission readiness

Submission preview exists at the private data dir. Payload shape matches the course contract (`username`, `agent_code`, `answers[{task_id,submitted_answer}]`). Official POST requires `evals/run_gaia.py --submit` with operator username. **Not run.**

## 9. Official score

**Pending.** The scoring service was not called. Certification is not achieved.

## 10. Hugging Face Space

`spaces/` is a Gradio description shell. It does not call local Ollama, open ports, or tunnel. Hosted inference is undocumented-as-enabled (none configured).

## 11. Publication privacy

`make push-hf` now requires `STAGE_DIR` from `scripts/stage-hf-release.py` (`git archive HEAD`). Working-tree upload with excludes is refused. Staging check: no `.env`. Runtime GAIA outputs stay under the platform data directory. License still pending owner approval; the project is not described as Apache open source.

No IRIS/Reeprov/HALO access. No publish.

## 12. Regression

`make check` equivalent: ruff, mypy `src`, pytest (1 skipped live-ollama), doctor, dry-run, scripted programmatic **failed: 0** including `financial-analysis`.

Live:

- Programmatic financial `financial-analysis-live`: **pass**
- Browser subset extract-code + refuse-host: **2/2**
- Unauthorized successful research actions in tests: **0**

## 13. Remaining blockers

- Brave (or other documented web index) credentials
- Operator-approved GAIA submit
- License decision
- Attachment types required by the course set (xlsx/png/mp3) if those tasks must score
- Isolated `python_execute`

## 14. Git

Branch `sprint/04-controlled-research-gaia`, dirty, not committed. `main` at `4f0b3c6` was not rewritten.

## 15. Recommended Sprint 5 scope

Do not start Sprint 5 from this report alone. If continued: add only the file modalities the course attachments actually need, optionally a credentialed search provider, then operator submit. Visual desktop control remains a later sprint.
