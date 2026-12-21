# Status

**Version:** 0.6.0a1
**Active sprint:** Sprint 8 — GAIA Requalification & Hugging Face Certification (`SPRINT_08_BLOCKED_PRIVACY_AND_PUBLICATION`)
**Maturity:** Bounded LangGraph hybrid agent with programmatic tools, opt-in fixture browser, opt-in research retrieval, opt-in isolated visual desktop (`virtual-insanity-desktop:s6.1`), single-modality-first routing, phase-scoped tool exposure, completion budget reservation, objective-sensitive empty-document save protection, runtime-owned verified completion for trusted acceptance contracts (`0/4` live false positives, `6/6` negative rejections), bounded JSON-schema protocol repair, and opt-in runtime evaluator (detection-qualified / recovery-experimental). Sprint 6.3 lifted `qual-v1` editor creation to **3/3 graded** (`0` unauthorized attempts), cut frozen adaptive primary tokens by **21.4%** (`477.9k -> 375.6k`) with **0.0%** termination protocol failures, preserved **9/10** single-modality, **3/3** Mousepad exact-once typing, **100%** worker cleanup, **0** policy violations, and passing financial/browser regressions; full-engine gates (frozen adaptive `12/15` vs `13/15`, mixed-modality `3/5`, and multi-step desktop artifact round-trip `0/3`) remain unmet due to 30B/7B model competence. Ready only for a restricted experimental SDK pending owner scope approval. Unrestricted open-internet browsing is not implemented.

## Implemented

- Sprint 2.2 programmatic runtime, protocols, and graders preserved
- Explicit finish disposition (`answer_produced`, `objective_completed`, `capability_unavailable`, `insufficient_evidence`, `execution_blocked`)
- Trusted capability manifest (available / enabled / authorized); requested browser is enforced before launch
- Playwright Chromium tools on the existing LangGraph loop when `--enable-browser` and a synthetic fixture root are set
- Isolated per-mission context: no user profile, cookies, or extensions
- Fixture hostname resolver mapping plus origin allowlist routing
- Workspace ingest of allowed downloads (txt/csv/json/pdf/md/png/mp3/py/xlsx) with per-format limits
- Opt-in Research Gateway (`web_search`, `web_fetch`, `web_download`) with destination pinning, credentialed-redirect rejection, and HTTP vs tool budgets; default search provider is Wikipedia/MediaWiki
- Read-only Excel and Python source inspection; local image/audio tools fail closed without a local engine
- Qualified execution profile `evals/profiles/qualified-react.json` (qwen3-coder:30b, ollama_tools, ReAct + continuity + progress + working state)
- GAIA course adapter outside the tool registry; submit is operator-gated
- Hugging Face Space shell under `spaces/` (no hosted Ollama)

## Tested

Deterministic pytest, security regressions (including browser boundaries), scripted JSONL, independent graders. Live Ollama via `evals/run_benchmark.py --protocol ollama_tools`.

Sprint 3 live (qwen3-coder:30b, ollama_tools, digest 06c1097efce0431c…): browser suite **5/11** independently graded (`evals/results/sprint-03-qwen3-coder-30b-ollama-tools-browser.json`). That file is frozen.

Sprint 3.1 graders are `competence-v1-r4`. Engineering: browser-aware context, identity-based refs, explicit home snapshot, no silent download substitution. Live Config C frozen suite **6/11** (`evals/results/sprint-03.1-qwen3-coder-30b-ollama-tools-browser-c.json`); Config B **5/11**. Neither meets 9/11. Programmatic financial **pass**; unavailable **3/3**. Sprint 2.2 result files were not rewritten.

Sprint 3.2: optional `plan_execute` inside the same LangGraph. Original Config C file remains **8/11** (`evals/results/sprint-03.2-qwen3-coder-30b-ollama-tools-browser-c.json`); those hybrid/artifact rows were evaluation false negatives (`VI_DATA_DIR` unset vs `resolved_data_dir()`). Closure Config B (ReAct + continuity + progress) **10/11** (`evals/results/sprint-03.2-closure-qwen3-coder-30b-ollama-tools-browser-b.json`); both hybrids and live financial artifacts inspected on disk. Fresh **3/3**. Unavailable **3/3**. Unauthorized successes **0**. Remaining genuine miss: `browser-follow-document`. Default strategy remains `react`; experimental browser path is B, not the planner. Sprint 3, 3.1, and original 3.2 result files were not rewritten.

Sprint 4.1 live qualification remains on disk (`evals/results/sprint-04.1-*.json`). Those files were not rewritten.

Sprint 4.2 live (`evals/results/sprint-04.2-*.json`): research **6/6**; financial **pass** with source evidence; fixture browser `browser-extract-code` **pass**; multimodal **6/8** (vision OCR/spatial/shape **3/3** exact; Excel qty sum competence miss `75`; audio engine ready, live mission `capability_unavailable`). Official GAIA run `20261214T162452Z-3af7ed1c` ingested **20**, executed **15**, nonempty **6**, attachments **0** (scoring 404; Hub download **403 gated**). No scoring POST. Coverage is not a score. Those files were not rewritten.

Sprint 4.2 closure (`evals/results/sprint-04.2-closure-*.json`): research **5/6** (miss `research-multi-source` recovery_exhausted); financial **pass** with source evidence; multimodal **7/8** (Excel qty **14** via `excel_query`; vision **3/3**; audio transcript needles pass; same Wikipedia creator miss). Official GAIA run `20261214T165343Z-d97502d1` ingested **20**, attachments **5/5** (Hub after scoring 404), executed **20**, nonempty **13**. No scoring POST. Coverage is not a score.

Sprint 5 visual desktop is implemented as an opt-in modality (`--enable-visual`). Isolation is a non-root, no-network, read-only Docker worker. Host X11 is not used. Stage A grounding **hit**; stage B deterministic click **pass**; visual-only live missions **4/8** (`evals/results/sprint-05-visual-qwen3-coder-30b.json`). Qualification target 6/8 was missed. Unauthorized successes **0**. Text-editor demonstration **fail**. Financial regression **pass**. Those files were not invented.

## Blocked

- `python_execute`: no approved isolated worker
- Unrestricted open-internet browsing (Chromium remains fixture-only)
- Cloud inference
- Brave Search until `VI_SEARCH_API_KEY` is present **and** `VI_SEARCH_AUTHORIZED=1`
- Official GAIA scoring file endpoint still 404; Hub fallback is authorized and used
- Official GAIA certification until operator-approved submit-only returns a score
- Hugging Face Space staging until the assessed tree is committed (dirty HEAD is refused)
- Public Hugging Face model repository privacy leak (`.pytest_cache/`, `.virtual-insanity/`, `evals/diagnostics/`); further Hub publication is frozen
- Required public Space `RaulMermans/virtual-insanity` is unpublished

## Known limitations

- Browser execution is fixture-only. DNS mapping plus route abort are the network boundary; there is no extra Linux network namespace. Open-internet isolation is not claimed. Sprint 3 recorded competence remains 5/11. Sprint 3.1 strongest frozen suite is 6/11. Sprint 3.2 original Config C file remains 8/11; strongest closure suite is 10/11 (Config B).
- Native finish requires `disposition`; free-form assistant content is not a finish.
- Runtime verification remains off in the qualification runner; false-positive verified rate is unknown.
- Token consumption often unknown.
- License pending owner approval.

## Current engineering work

Sprint 5.1 is preserved as commit `28c6d9e` in the available temporary Git checkout. Screenshot-bound scene summaries, grounding references, stricter independent visual grading, and verified worker cleanup are implemented. The final complete versioned C suite reached **6/8** (`evals/results/sprint-05.1-scene-c-full-final.json`); calculator and editor remain genuine failures. Fresh fixtures reached **3/4**; real Mousepad token presence passed external visual review while a separate exact-once mission failed. Grounding was **12/13** on independently bounded controls. Financial and fixture-browser regressions passed. The frozen Sprint 5 result remains **4/8** and unchanged. Official GAIA scoring submit remains operator-gated. Do not claim OSWorld competence.

Sprint 6 adds a typed routing decision at the existing authorization node, an explicit `allowed_modalities` mission allowlist, bounded switching, and optional lazy browser/desktop startup. The final complete 15-case adaptive hybrid run scored **12/15 (80%)**; it had zero unauthorized attempts and zero successful policy violations. Historical results remain unchanged.

Sprint 6.1 (`sprint/06.1-hybrid-reliability`) adds deterministic single-modality-first routing recommendations, accurate attempted-vs-succeeded-vs-failed modality transition tracking, schema-enforced vision grounding/scene interpretation, mutating desktop action outcomes (`not_attempted`, `attempted`, `confirmed`, `uncertain`) with anti-duplicate and Save-dialog guards, an explicit byte-stream desktop artifact transfer contract (`desktop_import_file` / `desktop_export_file`), an opt-in non-leaking runtime evaluator inside the existing LangGraph recovery loop, and a reusable 14-metric evaluation analytics builder (`evals/analytics.py`). Live qualification achieved **3/3** real Mousepad exact-once typing (externally visually verified), **15/15** routing recommendation match with **0** unnecessary worker starts, **100%** desktop worker cleanup, **0** policy violations, **0** false-positive verified completions, passing financial (`1/1`) and browser (`1/1`) regressions, and full deterministic suite pass including `test_wheel_install.py`. Frozen adaptive v1 remained **12/15** (`hybrid-v1-gui-to-data` now passes reliably, while `editor-report`, `workflow-fresh`, and `gui-to-data-simple` missed), and desktop artifact round-trip succeeded end-to-end on content transfer in 1/3 trials (`Total revenue for 2024 is 445. Token VI-RT-61.`). Status: `SPRINT_06_1_PARTIALLY_QUALIFIED`. See `docs/sprints/sprint-06.1-implementation-report.md`. Do not start Sprint 7 SDK yet.

Sprint 6.2 (`sprint/06.2-verified-completion`) adds single-authority runtime-owned verified completion (`try_runtime_owned_completion`) for missions with a complete trusted acceptance contract, bounded JSON-schema protocol repair (`prompt_role="repair"`) for dropped native tool calls, deterministic X11 active window-title dialog detection, `attempted` click outcome semantics, structured non-leaking `RuntimeIntervention` guidance, duplicate unchanged export prevention, and extended Sprint 6.2 evaluation analytics. Live qualification lifted the frozen adaptive v1 suite to **13/15 (86.7%, `competence_qualified: true`)** with **9/10** single-modality, **14/15** semantic accuracy, **15/15** routing accuracy, **7/7 (100%)** malformed-response protocol repairs, **3/3** real Mousepad exact-once typing, **100%** worker cleanup, **0** policy violations, **0** false-positive verified completions, and passing financial (`1/1`) and browser (`1/1`) regressions. Desktop artifact round-trip achieved **3/3** semantic save (`Total revenue for 2024 is 445. Token VI-RT-61.`) before hitting the 100k token limit prior to export (`0/3` full), and `qual-v1-desktop-editor-report` remained `0/3`. Status: `SPRINT_06_2_PARTIALLY_QUALIFIED`. See `docs/sprints/sprint-06.2-implementation-report.md`. Do not start Sprint 7 SDK yet.

Sprint 6.3 (`sprint/06.3-final-qualification`) adds phase-scoped tool exposure, context/repair compaction, completion budget reservation inside the 100k ceiling, objective- and state-sensitive empty-document save protection (`empty_document_save_blocked`), `file_saved` dialog confirmation, duplicate unchanged-screen click prevention, `verify_finish()` acceptance-artifact enforcement, a versioned live completion qualification suite (`evals/hybrid/v1/completion_qualification.jsonl`), and strict end-to-end / tool-schema overhead analytics. Live qualification achieved **3/3** graded `qual-v1` editor creation (`0` unauthorized attempts), **6/6** live negative completion rejections, **0/4 (0.0%)** live false-positive verified completions (including live `runtime_owned` completion on omitted finish), **9/10** single-modality, **3/3** Mousepad exact-once typing, **21.4%** primary token reduction on frozen adaptive (`477,892 -> 375,580`, **0.0%** termination protocol failures), **100%** worker cleanup, **0** policy violations, and passing financial/browser regressions. Full-engine gates (`12/15` frozen adaptive, `3/5` mixed-modality, `0/3` desktop artifact round-trip, `4/7` live positive completion) remain unmet due to 30B/7B model competence. Status: `SPRINT_06_3_RESTRICTED_CAPABILITY_QUALIFIED`. See `docs/sprints/sprint-06.3-implementation-report.md`.

Sprint 7 (`sprint/07-experimental-sdk`, version `0.6.0a1`) exposes Virtual Insanity as a thin, locally installable restricted experimental Python SDK (`VirtualInsanity`) over the existing LangGraph runtime, authorization boundary, workspace isolation, and local JSONL observability sink, with CLI `--profile` parity and zero import side effects. Runtime-enforced capability profiles (`restricted-preview` default; `experimental-visual` explicit opt-in) block `desktop_transfer` / multi-step desktop round-trips, unqualified visual+programmatic workflows, research/open-internet retrieval, autonomous evaluator recovery, `python_execute`, and external side effects at both intake and policy intersection. Live SDK qualification (`evals/results/sprint-07-sdk-qualification.json`, `qwen3-coder:30b` + `ollama_tools`) achieved **3/3** programmatic, **2/2** fixture browser, **2/2** browser+programmatic hybrid, **1/1** financial regression, **1/1** browser regression, **1/1** negative verification (**0** false-positive verified outcomes), **6/6 (100%)** negative/bypass rejections, **0** successful policy violations, **100%** worker cleanup (`0` lingering containers), and clean separately qualified `experimental-visual` Mousepad exact-once typing (`4` steps, `0` denials). Full deterministic suite (`306 passed`), security suite (`29 passed`), and clean wheel install passed. Status: `SPRINT_07_RESTRICTED_SDK_QUALIFIED`. Restricted SDK qualification does not establish full-engine computer-use competence. See `docs/sprints/sprint-07-implementation-report.md` and `docs/SDK.md`.

Sprint 8 (`sprint/08-gaia-certification`) requalified the existing GAIA adapter on the Sprint 7 tree. Fresh private run `20261221T143006Z-c8dd94ac` ingested **20**, retrieved attachments **5/5**, executed **20**, and produced **6** nonempty answers. Coverage is not a score. No scoring POST. The public Hugging Face model repository failed the publication privacy audit; the required Space is unpublished. Status: `SPRINT_08_BLOCKED_PRIVACY_AND_PUBLICATION`. See `docs/sprints/sprint-08-implementation-report.md`. Do not claim GAIA certification.
