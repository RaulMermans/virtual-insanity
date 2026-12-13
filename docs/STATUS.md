# Status

**Version:** 0.3.0
**Active sprint:** Sprint 3 — Browser Execution
**Maturity:** Bounded LangGraph hybrid agent with programmatic tools and opt-in fixture browser execution. Not a computer-use agent. Not qualified for open internet or desktop control.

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

Sprint 3 live (qwen3-coder:30b, ollama_tools, digest 06c1097efce0431c…): browser suite **5/11** independently graded (`evals/results/sprint-03-qwen3-coder-30b-ollama-tools-browser.json`); programmatic financial **pass**; unavailable latest **2/3**. Engineering fixture browser is in; model competence is not at the 80% bar. Sprint 2.2 result files were not rewritten.

## Blocked

- `python_execute`: no approved isolated worker
- Visual modality
- Open-internet browsing
- Cloud inference

## Known limitations

- Browser execution is fixture-only. DNS mapping plus route abort are the network boundary; there is no extra Linux network namespace. Live browser competence is 5/11 on the recorded suite.
- Native finish requires `disposition`; free-form assistant content is not a finish.
- Runtime verification remains off in the qualification runner; false-positive verified rate is unknown.
- Token consumption often unknown.
- License pending owner approval.

## Next sprint

Sprint 4 — GAIA Evaluation and Hugging Face Release, only after browser live evidence is recorded. Do not start from tests alone.
