# Sprint 5.1 plan — Desktop Intelligence

## Baseline and scope

- Start from GitHub `main` at `f8650f8`, matching the local source tree. The desktop environment mounts `.git` as an empty read-only directory; a temporary Git metadata checkout holds branch `sprint/05.1-desktop-intelligence`. No commits or publication.
- Preserve the frozen Sprint 5 result (4/8), model identities, native Ollama tools, LangGraph orchestration, and isolated Docker permissions.
- Do not run GAIA or expand host desktop access.

## Diagnosis

1. Reproduce the four failed missions with bounded private recordings and collect model usage, actions, screenshots, and independent evaluator state.
2. Qualify vision grounding against actual screenshot targets and independent fixture bounds. Separate fixture calculator from Galculator.
3. Identify failures in perception, focus, interaction, context, budget, completion, or evaluation.

## Implementation

1. Add screenshot-bound structured scene interpretation to the existing vision adapter, with bounded output and reuse while the screen is unchanged.
2. Bind model clicks to validated grounding references in an experimental profile; reject ambiguous coordinates and changed screens. Keep deterministic coordinates for the harness.
3. Keep compact current visual state in context, with bounded screenshot retention and progress signals from meaningful visual changes.
4. Fix worker cleanup verification and mission-deadline handling.
5. Version corrected visual grading and require saved editor file, exact filename, content, and requested actions.

## Qualification

- Compare the frozen baseline with scene and recovery configurations using the same model digests and budgets.
- Run selective failures and controls, then a complete frozen suite and fresh layouts/values. Demonstrate a real graphical application if the environment supports it.
- Run targeted regressions, full pytest, financial live regression, and fixture-browser regression. Record exact commands and results in the implementation report.
