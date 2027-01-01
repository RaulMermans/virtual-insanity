# Computer-use results

Internal suites, not external scores.

| Engine | Environment | Split | Model | Variant | Commit | Passed | 95% interval | False done | Median s | Failures |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| drift | real-browser-fixture-site | dev | qwen3.6:35b | ollama_tools | - | 13/13 | 77% to 100% | 0 | 13.9 | - |
| ghost | workspace | dev | qwen3.6:35b | ollama_tools | - | 6/6 | 61% to 100% | 0 | 10.7 | - |
| hybrid | mixed | dev | qwen3.6:35b | ollama_tools | - | 17/20 | 64% to 95% | 1 | 46.7 | recovery_exhausted 1, budget_or_timeout 1, modality_sequence_error 1 |
| live | simulated | dev | qwen3.6:35b | json_v2+thinking-off | 6b9604d | 30/50 | 46% to 72% | 14 | 3.2 | false_completion 14, no_progress 5, wrong_action_or_state 1 |
| live | simulated | dev | qwen3.6:35b | ollama_tools+thinking-off | 0280931 | 49/50 | 90% to 100% | 0 | 2.6 | invalid_action 1 |
| live | simulated | dev | qwen3.6:35b | ollama_tools+thinking-off | 08e8887 | 45/50 | 79% to 96% | 0 | 2.4 | invalid_model_response 5 |
| live | simulated | dev | qwen3.6:35b | ollama_tools+thinking-off | 450ff06 | 49/50 | 90% to 100% | 0 | 2.3 | invalid_action 1 |
| live | simulated | dev | qwen3.6:35b | ollama_tools+thinking-off | 55123c0 | 30/50 | 46% to 72% | 0 | 3.6 | success_not_claimed 20 |
| live | simulated | dev | qwen3.6:35b | ollama_tools+thinking-off | 5c824c0 | 94/100 | 88% to 97% | 0 | 2.1 | invalid_action 6 |
| live | simulated | dev | qwen3.6:35b | ollama_tools+thinking-off | f9ae50d | 45/50 | 79% to 96% | 0 | 2.7 | invalid_action 5 |
| live | simulated | dev | qwen3.6:35b | ollama_tools+thinking-off+runtime-verified | 450ff06 | 50/50 | 93% to 100% | 0 | 2.3 | - |
| live | simulated | dev | qwen3.6:35b | ollama_tools+thinking-on | 0280931 | 46/50 | 81% to 97% | 4 | 5.4 | false_completion 4 |
| live | simulated | dev | qwen3.6:35b | ollama_tools+thinking-on | 5c824c0 | 44/50 | 76% to 94% | 5 | 6.9 | false_completion 5, wrong_action_or_state 1 |
| live | simulated | dev | qwen3.6:35b | ollama_tools+thinking-on | f9ae50d | 41/50 | 69% to 90% | 9 | 17.0 | false_completion 9 |
| live | simulated | heldout-v2 | qwen3.6:35b | ollama_tools+thinking-off | 450ff06 | 49/51 | 87% to 99% | 1 | 2.3 | false_completion 1, invalid_action 1 |
| spectre | isolated-desktop | dev | qwen3.6:35b | ollama_tools | - | 10/12 | 55% to 95% | 0 | 83.7 | budget_or_timeout 2 |

## Live sessions

| Split | Model | Variant | Commit | Call s, median / P95 | First action s, median / P95 | Wrong claims | False verified | Interventions, passed / sessions |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| dev | qwen3.6:35b | json_v2+thinking-off | 6b9604d | 1.2 / 3.5 | 1.3 / 3.7 | claimed_without_success 14 | 0 | - |
| dev | qwen3.6:35b | ollama_tools+thinking-off | 0280931 | 1.0 / 1.7 | 0.9 / 1.3 | - | 0 | unusable_reply_retried 4/5 |
| dev | qwen3.6:35b | ollama_tools+thinking-off | 08e8887 | 0.9 / 1.6 | 0.9 / 1.2 | success_without_ending 5 | 0 | unusable_reply_retried 5/10 |
| dev | qwen3.6:35b | ollama_tools+thinking-off | 450ff06 | 0.9 / 1.7 | 0.9 / 1.2 | - | 0 | unusable_reply_retried 0/1 |
| dev | qwen3.6:35b | ollama_tools+thinking-off | 55123c0 | 1.0 / 1.6 | 0.9 / 1.3 | success_labelled_answer_produced 20 | - | - |
| dev | qwen3.6:35b | ollama_tools+thinking-off | 5c824c0 | 1.0 / 1.7 | 0.9 / 1.3 | - | 0 | unusable_reply_retried 0/6 |
| dev | qwen3.6:35b | ollama_tools+thinking-off | f9ae50d | 1.0 / 1.8 | 0.9 / 2.9 | - | 0 | unusable_reply_retried 0/5 |
| dev | qwen3.6:35b | ollama_tools+thinking-off+runtime-verified | 450ff06 | 1.0 / 1.6 | 1.0 / 1.5 | - | 0 | unusable_reply_retried 6/6 |
| dev | qwen3.6:35b | ollama_tools+thinking-on | 0280931 | 2.0 / 7.8 | 2.5 / 3.7 | claimed_without_success 4 | 0 | - |
| dev | qwen3.6:35b | ollama_tools+thinking-on | 5c824c0 | 1.9 / 8.1 | 2.4 / 3.8 | claimed_without_success 5 | 0 | unusable_reply_retried 1/1 |
| dev | qwen3.6:35b | ollama_tools+thinking-on | f9ae50d | 6.2 / 50.1 | 5.9 / 41.5 | claimed_without_success 9 | 0 | unusable_reply_retried 2/2 |
| heldout-v2 | qwen3.6:35b | ollama_tools+thinking-off | 450ff06 | 0.8 / 2.1 | 0.8 / 1.2 | claimed_without_success 1 | 0 | completion_challenged 1/2, declined_repeat_refused 3/3, unusable_reply_retried 7/8 |
