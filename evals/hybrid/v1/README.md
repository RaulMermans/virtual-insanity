# Hybrid evaluation v1

`cases.jsonl` freezes 15 synthetic missions. Each case uses a 28-step, 28-model-call, 28-tool-call, 100,000-token, 300-second ceiling. The runner is `evals/run_benchmark.py --suite hybrid`; use `--task-id` for selective runs. Existing graders are `competence-v1-r4`; `hybrid_desktop` is `hybrid-v1-r1` and additionally inspects actual isolated GUI state, the required programmatic tool, execution order, and the final answer.

The suite includes programmatic calculations and document analysis, browser navigation and downloads, browser/programmatic financial artifacts, visual-only interaction, an editor deliverable, two fresh visual layouts, programmatic-to-visual data entry, and two visual-to-programmatic label processing cases. The programmatic calculation case enables browser and visual as optional capabilities to measure unused-worker avoidance. Visual-only cases forbid programmatic substitution.

Applicability for four baselines is recorded in `applicability.json`. A baseline is unsupported on a case when the required application or tool capability is outside that baseline. The final complete adaptive run is `evals/results/sprint-06-hybrid-v1-full-final.json`; the first full run, selective runs, and three baseline runs have distinct files. See the Sprint 6 implementation report for observed results and the negative single-modality comparison.

`applicability.json` freezes the case matrix. Run each comparable baseline with `--baseline programmatic_only`, `--baseline browser_only`, or `--baseline visual_only`. The runner filters unsupported cases and sets the mission's `allowed_modalities` so a browser-only run cannot use programmatic tools. Compare only the intersection of case IDs with the adaptive run, using the same budgets and grader.

The graphical fixtures and grader state remain outside model context. Do not copy fixture state into prompts. No cross-environment file transfer is exercised in v1; the browser download to workspace is the existing authorized transfer path.
