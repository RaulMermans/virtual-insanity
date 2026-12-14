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

Sprint 3.2: optional `plan_execute` inside the same LangGraph. Frozen Config C suite **8/11** (`evals/results/sprint-03.2-qwen3-coder-30b-ollama-tools-browser-c.json`). Target 9/11 missed. Hybrids failed. Fresh browser **3/3**. Unavailable **3/3**. Unauthorized successes **0**. Default strategy remains `react`. Sprint 3 and 3.1 result files were not rewritten.

## Blocked

- `python_execute`: no approved isolated worker
- Visual modality
- Open-internet browsing
- Cloud inference

## Known limitations

- Browser execution is fixture-only. DNS mapping plus route abort are the network boundary; there is no extra Linux network namespace. Open-internet isolation is not claimed. Sprint 3 recorded competence remains 5/11. Sprint 3.1 strongest frozen suite is 6/11. Sprint 3.2 strongest frozen suite is 8/11.
- Native finish requires `disposition`; free-form assistant content is not a finish.
- Runtime verification remains off in the qualification runner; false-positive verified rate is unknown.
- Token consumption often unknown.
- License pending owner approval.

## Next sprint

Sprint 4 — GAIA Evaluation and Hugging Face Release, only after Sprint 3.x live evidence is recorded. Do not start Sprint 4 from tests alone. 8/11 with failing hybrids is not Sprint 4 evidence.
