# Computer-use results

Internal suites, not external scores.

| Engine | Environment | Split | Model | Variant | Passed | 95% interval | False done | Median s | Failures |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| drift | real-browser-fixture-site | dev | qwen3.6:35b | ollama_tools | 7/7 | 65% to 100% | 0 | 12.3 | - |
| ghost | workspace | dev | qwen3.6:35b | ollama_tools | 22/23 | 79% to 99% | 1 | 4.9 | semantic_or_state_miss 1 |
| ghost | workspace | heldout | qwen3.6:35b | ollama_tools | 5/5 | 57% to 100% | 0 | 5.3 | - |
| hybrid | mixed | dev | qwen3.6:35b | ollama_tools | 5/6 | 44% to 97% | 0 | 45.4 | recovery_exhausted 1 |
| live | simulated | dev | qwen3.5:4b | ollama_tools | 22/30 | 56% to 86% | 8 | 19.3 | false_completion 8 |
| live | simulated | dev | qwen3.6:35b | ollama_tools | 33/50 | 52% to 78% | 1 | 7.0 | success_not_claimed 7, wrong_action_or_state 4, invalid_action 3, budget_exceeded 2, false_completion 1 |
| live | simulated | heldout | qwen3.6:35b | ollama_tools | 28/30 | 79% to 98% | 0 | 6.6 | success_not_claimed 1, budget_exceeded 1 |
| spectre | fixture-image | dev | qwen2.5vl:7b | pixel-max1920 | 24/24 | 86% to 100% | - | 0.8 | - |
| spectre | fixture-image | dev | qwen3.6:35b | norm1000 | 18/24 | 55% to 88% | - | 5.3 | grounding_miss 6 |
| spectre | fixture-image | dev | qwen3.6:35b | pixel | 8/24 | 18% to 53% | - | 5.2 | grounding_wrong_space 12, grounding_miss 4 |
| spectre | isolated-desktop | dev | qwen3.6:35b | ollama_tools | 0/1 | 0% to 79% | 0 | 100.8 | recovery_exhausted 1 |
| spectre | isolated-desktop | dev | qwen3.6:35b | visual-only | 6/8 | 41% to 93% | 0 | 48.9 | recovery_exhausted 1, budget_exceeded 1 |
