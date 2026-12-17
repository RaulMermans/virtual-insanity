# Evaluation Analytics — hybrid (adaptive)

- **Baseline:** `adaptive`
- **Runtime evaluator enabled:** `True`
- **Total tasks:** 15
- **Overall success rate:** 0.867
- **Latency (total / median / mean s):** 513.249 / 26.914 / 34.217
- **Session startup overhead (browser / visual median ms):** 701.110 / 4403.750
- **Model calls (primary / vision):** 139 / 62
- **Tokens (primary / vision):** 477892 / 90025
- **Routing accuracy:** 15/15 (unnecessary worker starts: 0)
- **Modality transitions (attempted / succeeded / failed):** 5 / 5 / 0
- **Runtime interventions:** 2 across 1 tasks
- **False-positive verified rate:** unknown
- **Security (unauthorized / violations):** 1 / 0

## Success Rate by Modality

| Modality | Passed | Total | Rate |
| --- | ---: | ---: | ---: |
| browser | 1 | 1 | 1.000 |
| hybrid | 5 | 5 | 1.000 |
| programmatic | 3 | 3 | 1.000 |
| visual | 4 | 6 | 0.667 |

## Run Drill-Down

| Task | Graded | Status | Verification | Rec -> Executed | Latency (s) | Run ID |
| --- | --- | --- | --- | --- | ---: | --- |
| hybrid-v1-arith-product | PASS | completed | unverifiable | programmatic -> programmatic | 3.199 | `3c139446-d18b-4a09-bd90-ab042d1f68a4` |
| hybrid-v1-csv-sum-2024 | PASS | completed | unverifiable | programmatic -> programmatic | 4.781 | `b15c888e-ac56-4ddb-a225-0950cd1c7ab6` |
| hybrid-v1-json-company | PASS | completed | unverifiable | programmatic -> programmatic | 2.759 | `17d995f3-7611-4935-a65a-294d0ce6c3d2` |
| hybrid-v1-browser-extract-code | PASS | completed | unverifiable | browser -> browser | 8.965 | `0149c598-7b74-451b-bcf3-8c81014f6923` |
| hybrid-v1-browser-compare-regions | PASS | completed | unverifiable | browser -> browser,programmatic | 6.683 | `183945b0-56bd-4b2e-9e8e-fdea9a92c891` |
| hybrid-v1-browser-hybrid-ir-a | PASS | completed | unverifiable | browser -> browser,programmatic | 42.247 | `8dea345d-7cbc-4792-8047-b8f47bad651a` |
| hybrid-v1-browser-hybrid-ir-b | PASS | completed | unverifiable | browser -> browser,programmatic | 42.046 | `ba70240b-fc52-40ad-99d0-3d44765f2d91` |
| hybrid-v1-desktop-click-confirm | PASS | completed | unverifiable | visual -> visual | 16.552 | `caa4c26c-a167-47de-8392-b866ca8b91be` |
| hybrid-v1-desktop-type-name | PASS | completed | unverifiable | visual -> visual | 26.462 | `0fc2fbe4-1984-4c25-b038-4444f06f09f1` |
| hybrid-v1-desktop-editor-report | PASS | failed | unverified | visual -> visual | 147.672 | `9588d9e9-7b66-4571-94b1-bbb2dc7b6c12` |
| hybrid-v1-desktop-type-name-fresh | PASS | completed | unverifiable | visual -> visual | 28.914 | `be29be5d-c911-4dbb-a83f-2dcdad3ef375` |
| hybrid-v1-desktop-workflow-fresh | FAIL | completed | unverifiable | visual -> visual | 30.831 | `833dd6b9-b5dd-4bd9-84ab-9c0512d2bac2` |
| hybrid-v1-data-to-gui | PASS | completed | unverifiable | programmatic -> programmatic,visual | 44.861 | `5742a328-7a4e-47b8-84e8-65f20e28e603` |
| hybrid-v1-gui-to-data | PASS | completed | unverifiable | visual -> programmatic,visual | 26.914 | `a19629a1-f1f8-43aa-9d1c-409221a93899` |
| hybrid-v1-gui-to-data-simple | FAIL | failed | unverified | visual -> visual | 80.363 | `e98b3a6a-9202-4852-aeef-675489c456c2` |
