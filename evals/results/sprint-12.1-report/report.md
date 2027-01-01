# Computer-use results

Internal suites, not external scores.

| Engine | Environment | Split | Model | Variant | Commit | Passed | 95% interval | False done | Median s | Failures |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| host-driver | isolated-desktop | dev | none | scale-1.0 | 2b81be9 | 18/18 | 82% to 100% | - | 0.7 | - |
| host-driver | isolated-desktop | dev | none | scale-1.5 | 2b81be9 | 18/18 | 82% to 100% | - | 0.9 | - |
| host-driver | isolated-desktop | dev | none | scale-2.0 | 2b81be9 | 18/18 | 82% to 100% | - | 1.3 | - |
| live | simulated | dev | x3-ollama-qwen36-35b | ollama_tools+thinking-off | a03e6c2 | 45/50 | 79% to 96% | 0 | 2.7 | success_not_claimed 5 |
| live | simulated | dev | qwen3.6:35b | ollama_tools+thinking-off | 7dd27a4 | 39/50 | 65% to 87% | 11 | 2.1 | false_completion 11 |
| live | simulated | dev | qwen3.6:35b | ollama_tools+thinking-off | 983971f | 39/50 | 65% to 87% | 6 | 2.3 | false_completion 6, wrong_action_or_state 5 |
| live | simulated | dev | qwen3.6:35b | ollama_tools+thinking-off | fc9be68 | 50/50 | 93% to 100% | 0 | 2.1 | - |
| live | simulated | dev | qwen3.6:35b | ollama_tools+thinking-off | fed45c1 | 150/150 | 98% to 100% | 0 | 2.6 | - |
| live | simulated | heldout-v3 | qwen3.6:35b | ollama_tools+thinking-off | 7dd27a4 | 43/51 | 72% to 92% | 3 | 2.2 | wrong_action_or_state 5, false_completion 3 |
| live | simulated | heldout-v3 | qwen3.6:35b | ollama_tools+thinking-off | 983971f | 42/51 | 70% to 90% | 6 | 2.1 | false_completion 6, wrong_action_or_state 3 |
| live | simulated | heldout-v3 | qwen3.6:35b | ollama_tools+thinking-off | fc9be68 | 46/51 | 79% to 96% | 5 | 2.2 | false_completion 5 |
| live | simulated | heldout-v3 | qwen3.6:35b | ollama_tools+thinking-off | fed45c1 | 51/51 | 93% to 100% | 0 | 2.3 | - |
| live | simulated | heldout-v4 | qwen3.6:35b | ollama_tools+thinking-off | fed45c1 | 62/72 | 76% to 92% | 8 | 2.6 | false_completion 8, success_not_claimed 2 |
| live | simulated | heldout-v4 | qwen3.6:35b | ollama_tools+thinking-off+memory-on | fed45c1 | 63/72 | 78% to 93% | 8 | 2.2 | false_completion 8, success_not_claimed 1 |
| live | simulated | heldout-v4 | qwen3.6:35b | ollama_tools+thinking-off+runtime-verified | fed45c1 | 66/72 | 83% to 96% | 3 | 2.6 | false_completion 3, wrong_action_or_state 3 |

## Live sessions

| Started | Split | Model | Variant | Commit | Valid first answers | Repaired | Call s, median / P95 | First action s, median / P95 | Wrong claims | False verified | Peak GPU GiB | Interventions, passed / sessions |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2027-01-01T17:16 | dev | qwen3.6:35b | ollama_tools+thinking-off | 7dd27a4 | 126/126 | 0/0 | 1.1 / 1.3 | 0.9 / 1.4 | claimed_without_success 11 | 0 | 29.7 | completion_challenged 10/11 |
| 2027-01-01T17:18 | heldout-v3 | qwen3.6:35b | ollama_tools+thinking-off | 7dd27a4 | 111/111 | 0/0 | 1.0 / 1.5 | 1.0 / 1.3 | claimed_without_success 3 | 0 | 29.8 | completion_challenged 5/8, unusable_reply_retried 3/3 |
| 2027-01-01T17:20 | dev | qwen3.6:35b | ollama_tools+thinking-off | 983971f | 125/125 | 0/0 | 1.1 / 1.5 | 1.0 / 1.5 | claimed_without_success 6 | 0 | 29.9 | completion_challenged 10/11 |
| 2027-01-01T17:23 | heldout-v3 | qwen3.6:35b | ollama_tools+thinking-off | 983971f | 117/117 | 0/0 | 1.0 / 1.5 | 0.9 / 2.1 | claimed_without_success 6 | 0 | 30.0 | completion_challenged 12/15, unusable_reply_retried 3/3 |
| 2027-01-01T17:27 | dev | qwen3.6:35b | ollama_tools+thinking-off | fc9be68 | 140/140 | 0/0 | 1.0 / 1.3 | 1.0 / 1.4 | - | 0 | 30.1 | completion_challenged 10/10 |
| 2027-01-01T17:29 | heldout-v3 | qwen3.6:35b | ollama_tools+thinking-off | fc9be68 | 129/129 | 0/0 | 1.0 / 1.4 | 0.9 / 1.5 | claimed_without_success 5 | 0 | 30.2 | completion_challenged 4/9, unusable_reply_retried 3/3 |
| 2027-01-01T18:05 | heldout-v3 | qwen3.6:35b | ollama_tools+thinking-off | fed45c1 | 123/123 | 0/0 | 1.1 / 1.6 | 1.0 / 1.6 | - | 0 | 29.8 | completion_challenged 3/3, unusable_reply_retried 3/3 |
| 2027-01-01T18:08 | dev | qwen3.6:35b | ollama_tools+thinking-off | fed45c1 | 405/405 | 0/0 | 1.1 / 1.5 | 1.0 / 1.5 | - | 0 | 29.9 | completion_challenged 15/15 |
| 2027-01-01T18:16 | heldout-v4 | qwen3.6:35b | ollama_tools+thinking-off | fed45c1 | 196/196 | 0/0 | 1.1 / 1.5 | 0.9 / 2.2 | claimed_without_success 8, success_labelled_answer_produced 2 | 0 | 30.2 | completion_challenged 5/6, unusable_reply_retried 3/3 |
| 2027-01-01T18:19 | heldout-v4 | qwen3.6:35b | ollama_tools+thinking-off+runtime-verified | fed45c1 | 204/204 | 0/0 | 1.0 / 1.5 | 0.9 / 3.3 | claimed_without_success 3 | 0 | 30.3 | claim_rejected 6/9, label_corrected 6/6, objective_not_met 6/9, unusable_reply_retried 3/3 |
| 2027-01-01T18:23 | heldout-v4 | qwen3.6:35b | ollama_tools+thinking-off+memory-on | fed45c1 | 189/189 | 0/0 | 1.0 / 1.4 | 0.9 / 2.1 | success_labelled_answer_produced 1, claimed_without_success 8 | 0 | 30.4 | completion_challenged 6/6, unusable_reply_retried 3/3 |
| 2027-01-01T18:58 | dev | x3-ollama-qwen36-35b | ollama_tools+thinking-off | a03e6c2 | 135/135 | 0/0 | 1.3 / 1.8 | 1.2 / 1.9 | success_labelled_answer_produced 5 | 0 | 31.3 | completion_challenged 5/5 |

## Notes on against off

Same commit and settings.

| Split | Model | Commit | Cases | Better | Worse |
| --- | --- | --- | --- | --- | --- |
| heldout-v4 | qwen3.6:35b | fed45c1 | 24 | h4-already-open, h4-other-value, h4-pick-by-value | h4-full-folder |

## Cancel and provider timings

| Measure | n | Median s | P95 s | Max s | Source |
| --- | --- | --- | --- | --- | --- |
| cancel: our call returned | 8 | 0.001 | 0.004 | 0.004 | sprint-12.1-cancel-halo.json |
| cancel: GPU quiet | 3 | 3.717 | 3.834 | 3.834 | sprint-12.1-cancel-halo.json |
| cancel: next answer received | 8 | 6.046 | 6.482 | 6.482 | sprint-12.1-cancel-halo.json |
| cancel: our call returned | 15 | 0.001 | 0.001 | 0.001 | sprint-12.1-cancel-ollama.json |
| cancel: GPU quiet | 15 | 2.174 | 2.38 | 2.38 | sprint-12.1-cancel-ollama.json |
| cancel: next answer received | 15 | 3.234 | 3.437 | 3.437 | sprint-12.1-cancel-ollama.json |
