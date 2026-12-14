# Status

**Version:** 0.3.0
**Active sprint:** Sprint 3.2 — Mission Planning and Execution
**Maturity:** Bounded LangGraph hybrid agent with programmatic tools, opt-in fixture browser execution, and an optional plan-and-execute strategy. Not a computer-use agent. Not qualified for open internet or desktop control.

## Implemented

- Sprint 2.2 programmatic runtime, protocols, and graders preserved
- Explicit finish disposition (`answer_produced`, `objective_completed`, `capability_unavailable`, `insufficient_evidence`, `execution_blocked`)
- Trusted capability manifest (available / enabled / authorized); requested browser is enforced before launch
- Playwright Chromium tools on the existing LangGraph loop when `--enable-browser` and a synthetic fixture root are set
- Isolated per-mission context: no user profile, cookies, or extensions
- Fixture hostname resolver mapping plus origin allowlist routing
- Workspace ingest of allowed downloads (txt/csv/json/pdf/md)

## Tested

Deterministic pytest, security regressions (including browser boundaries), scripted JSONL, independent graders. Live Ollama via `evals/run_benchmark.py --protocol ollama_tools`.

Sprint 3 live (qwen3-coder:30b, ollama_tools, digest 06c1097efce0431c…): browser suite **5/11** independently graded (`evals/results/sprint-03-qwen3-coder-30b-ollama-tools-browser.json`). That file is frozen.

Sprint 3.1 graders are `competence-v1-r4`. Engineering: browser-aware context, identity-based refs, explicit home snapshot, no silent download substitution. Live Config C frozen suite **6/11** (`evals/results/sprint-03.1-qwen3-coder-30b-ollama-tools-browser-c.json`); Config B **5/11**. Neither meets 9/11. Programmatic financial **pass**; unavailable **3/3**. Sprint 2.2 result files were not rewritten.

Sprint 3.2: optional `plan_execute` inside the same LangGraph. Original Config C file remains **8/11** (`evals/results/sprint-03.2-qwen3-coder-30b-ollama-tools-browser-c.json`); those hybrid/artifact rows were evaluation false negatives (`VI_DATA_DIR` unset vs `resolved_data_dir()`). Closure Config B (ReAct + continuity + progress) **10/11** (`evals/results/sprint-03.2-closure-qwen3-coder-30b-ollama-tools-browser-b.json`); both hybrids and live financial artifacts inspected on disk. Fresh **3/3**. Unavailable **3/3**. Unauthorized successes **0**. Remaining genuine miss: `browser-follow-document`. Default strategy remains `react`; experimental browser path is B, not the planner. Sprint 3, 3.1, and original 3.2 result files were not rewritten.

## Blocked

- `python_execute`: no approved isolated worker
- Visual modality
- Open-internet browsing
- Cloud inference

## Known limitations

- Browser execution is fixture-only. DNS mapping plus route abort are the network boundary; there is no extra Linux network namespace. Open-internet isolation is not claimed. Sprint 3 recorded competence remains 5/11. Sprint 3.1 strongest frozen suite is 6/11. Sprint 3.2 original Config C file remains 8/11; strongest closure suite is 10/11 (Config B).
- Native finish requires `disposition`; free-form assistant content is not a finish.
- Runtime verification remains off in the qualification runner; false-positive verified rate is unknown.
- Token consumption often unknown.
- License pending owner approval.

## Next sprint

Sprint 4 — GAIA Evaluation and Hugging Face Release is **not** started. Fixture 10/11 with download-backed hybrids is not open-internet or GAIA evidence.
