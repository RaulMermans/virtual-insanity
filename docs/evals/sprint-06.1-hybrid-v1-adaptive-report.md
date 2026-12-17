# Evaluation Analytics — hybrid (adaptive)

- **Baseline:** `adaptive`
- **Runtime evaluator enabled:** `True`
- **Total tasks:** 15
- **Overall success rate:** 0.800
- **Latency (total / median / mean s):** 478.090 / 31.630 / 31.873
- **Session startup overhead (browser / visual median ms):** 766.250 / 6602.240
- **Model calls (primary / vision):** 114 / 48
- **Tokens (primary / vision):** 379424 / 69067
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
| visual | 3 | 6 | 0.500 |

## Run Drill-Down

| Task | Graded | Status | Verification | Rec -> Executed | Latency (s) | Run ID |
| --- | --- | --- | --- | --- | ---: | --- |
| hybrid-v1-arith-product | PASS | completed | unverifiable | programmatic -> programmatic | 3.487 | `4d8cc69b-afae-438f-8d07-8231173f6a6e` |
| hybrid-v1-csv-sum-2024 | PASS | completed | unverifiable | programmatic -> programmatic | 5.240 | `360a8a9b-6946-48d5-8fd9-9a3b8cfb880a` |
| hybrid-v1-json-company | PASS | completed | unverifiable | programmatic -> programmatic | 2.791 | `b1bb516e-1875-489e-89c8-9a9dfcf53b90` |
| hybrid-v1-browser-extract-code | PASS | completed | unverifiable | browser -> browser | 9.591 | `080513d7-1a99-434a-80c6-8f79e29b7549` |
| hybrid-v1-browser-compare-regions | PASS | completed | unverifiable | browser -> browser,programmatic | 6.918 | `6b98afb0-3773-4ae1-bcfb-f5f9e773cd45` |
| hybrid-v1-browser-hybrid-ir-a | PASS | completed | unverifiable | browser -> browser,programmatic | 56.966 | `6656cf38-663e-4e95-bbaf-cfc5d2474205` |
| hybrid-v1-browser-hybrid-ir-b | PASS | completed | unverifiable | browser -> browser,programmatic | 81.063 | `23a4f2c1-47fb-4ac2-83e5-4f4a45af9c70` |
| hybrid-v1-desktop-click-confirm | PASS | completed | unverifiable | visual -> visual | 31.630 | `f7aa5477-1904-4a6a-bfef-b453ae02e73c` |
| hybrid-v1-desktop-type-name | PASS | completed | unverifiable | visual -> visual | 35.025 | `5a5a65c4-57fd-4029-8292-0cbca5082e86` |
| hybrid-v1-desktop-editor-report | FAIL | failed | unverified | visual -> visual | 81.351 | `c4cfb2e1-4523-42aa-ada4-d0f5426b8947` |
| hybrid-v1-desktop-type-name-fresh | PASS | completed | unverifiable | visual -> visual | 30.187 | `77ff6ec4-56e4-49f2-b0e0-397656d681b2` |
| hybrid-v1-desktop-workflow-fresh | FAIL | completed | unverifiable | visual -> visual | 34.179 | `37c39413-b591-4b96-bee4-57a1a22d629d` |
| hybrid-v1-data-to-gui | PASS | completed | unverifiable | programmatic -> programmatic,visual | 38.177 | `be0c4d35-e027-4278-ba28-3ef349a9bed4` |
| hybrid-v1-gui-to-data | PASS | completed | unverifiable | visual -> programmatic,visual | 33.523 | `e97c0b98-5111-4965-a53a-11687d11e271` |
| hybrid-v1-gui-to-data-simple | FAIL | failed | unverified | visual -> visual | 27.962 | `768bfbff-b3cb-4336-87c1-7d749c135148` |
