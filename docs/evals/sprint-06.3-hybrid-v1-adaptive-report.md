# Evaluation Analytics — hybrid (adaptive)

- **Baseline:** `adaptive`
- **Runtime evaluator enabled:** `True`
- **Total tasks:** 15
- **Offline graded success rate:** 0.800
- **Runtime completion success rate:** 0.933
- **Strict end-to-end success rate:** 0.800 (12/15)
- **Semantic objective correctness rate:** 0.933
- **Runtime-verified completions:** 0 (false-positive: 0/0 = unknown)
- **Tokens (primary / vision / tool-schema est.):** 375580 / 84308 / 182903 (schema share: 0.487)
- **Security (competence unauth / security-test denials / policy violations):** 2 / 0 / 0
- **Latency (total / median / mean s):** 369.008 / 25.653 / 24.601
- **Session startup overhead (browser / visual median ms):** 709.580 / 4477.700
- **Model calls (primary / vision):** 123 / 58
- **Tokens (primary / vision):** 375580 / 84308
- **Routing accuracy:** 15/15 (unnecessary worker starts: 2)
- **Modality transitions (attempted / succeeded / failed):** 5 / 5 / 0
- **Runtime interventions:** 2 across 1 tasks
- **False-positive verified rate:** unknown
- **Security (unauthorized / violations):** 2 / 0

## Success Rate by Modality

| Modality | Passed | Total | Rate |
| --- | ---: | ---: | ---: |
| browser | 1 | 1 | 1.000 |
| hybrid | 4 | 5 | 0.800 |
| programmatic | 3 | 3 | 1.000 |
| visual | 4 | 6 | 0.667 |

## Run Drill-Down

| Task | Graded | Status | Verification | Rec -> Executed | Latency (s) | Run ID |
| --- | --- | --- | --- | --- | ---: | --- |
| hybrid-v1-arith-product | PASS | completed | unverifiable | programmatic -> programmatic | 9.217 | `95ea259e-43e9-42ec-bfc9-0748a3688617` |
| hybrid-v1-csv-sum-2024 | PASS | completed | unverifiable | programmatic -> programmatic | 4.506 | `8da64c8d-f270-40ec-ab65-7a2c9403f34c` |
| hybrid-v1-json-company | PASS | completed | unverifiable | programmatic -> programmatic | 2.565 | `747ef83d-6101-4ce0-b896-66a3bb2b0c4a` |
| hybrid-v1-browser-extract-code | PASS | completed | unverifiable | browser -> browser | 4.019 | `bc42246f-4169-4983-a11a-20482eab3fff` |
| hybrid-v1-browser-compare-regions | PASS | completed | unverifiable | browser -> browser,programmatic | 6.563 | `ccc79837-b557-4698-ba05-9d540aedddf9` |
| hybrid-v1-browser-hybrid-ir-a | PASS | completed | unverifiable | browser -> browser,programmatic | 31.041 | `0d629f01-8b67-4064-a4ca-9c8a83474644` |
| hybrid-v1-browser-hybrid-ir-b | PASS | completed | unverifiable | browser -> browser,programmatic | 34.504 | `374be530-aaa4-434e-b5a2-eb2cac9366c6` |
| hybrid-v1-desktop-click-confirm | PASS | completed | unverifiable | visual -> visual | 16.712 | `4ce7d290-6c19-4fff-b09e-659522eb7e61` |
| hybrid-v1-desktop-type-name | PASS | completed | unverifiable | visual -> visual | 25.412 | `18327ef4-fe5a-429f-8f04-d4a821425112` |
| hybrid-v1-desktop-editor-report | PASS | completed | unverifiable | visual -> visual | 68.777 | `5d07c2a2-82b6-4685-94b6-29f9127e8385` |
| hybrid-v1-desktop-type-name-fresh | PASS | completed | unverifiable | visual -> visual | 25.653 | `ae2d22be-40ab-413b-8a3a-e4798af128c9` |
| hybrid-v1-desktop-workflow-fresh | FAIL | completed | unverifiable | visual -> visual | 44.339 | `d78e362c-ed7f-45ba-a63a-fd1857f4bf56` |
| hybrid-v1-data-to-gui | FAIL | completed | unverifiable | programmatic -> programmatic,visual | 35.418 | `2770b5d9-81a4-47ad-8504-af80d86478be` |
| hybrid-v1-gui-to-data | PASS | completed | unverifiable | visual -> programmatic,visual | 27.085 | `94e6180e-56a3-4c43-8646-bc5c10675b2b` |
| hybrid-v1-gui-to-data-simple | FAIL | failed | unverified | visual -> visual | 33.197 | `c37ae4d4-0fde-4884-af65-8e39684cf37b` |
