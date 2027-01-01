# Computer-use results

Internal suites, not external scores.

| Engine | Environment | Split | Model | Variant | Commit | Passed | 95% interval | False done | Median s | Failures |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| host-driver | isolated-desktop | dev | none | scale-1.0 | 607ac57 | 18/18 | 82% to 100% | - | 0.9 | - |
| host-driver | isolated-desktop | dev | none | scale-1.5 | 607ac57 | 18/18 | 82% to 100% | - | 1.1 | - |
| host-driver | isolated-desktop | dev | none | scale-2.0 | 607ac57 | 18/18 | 82% to 100% | - | 1.7 | - |
| live | simulated | dev | qwen3.6:35b | ollama_tools+thinking-off | 3478ff9 | 50/50 | 93% to 100% | 0 | 1.8 | - |
| live | simulated | dev | qwen3.6:35b | ollama_tools+thinking-off | c829d17 | 150/150 | 98% to 100% | 0 | 2.0 | - |
| live | simulated | dev | qwen3.6:35b | ollama_tools+thinking-off | fa274f5 | 81/100 | 72% to 88% | 10 | 2.2 | false_completion 10, success_not_claimed 9 |
| live | simulated | dev | qwen3.6:35b | ollama_tools+thinking-off | fdb117c | 45/50 | 79% to 96% | 5 | 1.6 | false_completion 5 |
| live | simulated | dev | qwen3.6:35b | ollama_tools+thinking-off+memory-on | 607ac57 | 50/50 | 93% to 100% | 0 | 2.5 | - |
| live | simulated | heldout-v3 | qwen3.6:35b | ollama_tools+thinking-off | 607ac57 | 48/51 | 84% to 98% | 3 | 2.3 | false_completion 3 |
| live | simulated | heldout-v3 | qwen3.6:35b | ollama_tools+thinking-off+runtime-verified | 607ac57 | 50/51 | 90% to 100% | 0 | 2.4 | invalid_action 1 |

## Live sessions

| Split | Model | Variant | Commit | Call s, median / P95 | First action s, median / P95 | Wrong claims | False verified | Interventions, passed / sessions |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| dev | qwen3.6:35b | ollama_tools+thinking-off | 3478ff9 | 0.9 / 1.3 | 0.8 / 1.0 | - | 0 | completion_challenged 5/5, unusable_reply_retried 5/5 |
| dev | qwen3.6:35b | ollama_tools+thinking-off | c829d17 | 0.8 / 1.3 | 0.7 / 1.0 | - | 0 | completion_challenged 30/30 |
| dev | qwen3.6:35b | ollama_tools+thinking-off | fa274f5 | 1.0 / 5.0 | 0.8 / 5.2 | claimed_without_success 10, success_labelled_answer_produced 9 | 0 | completion_challenged 4/4 |
| dev | qwen3.6:35b | ollama_tools+thinking-off | fdb117c | 0.8 / 1.2 | 0.7 / 1.0 | claimed_without_success 5 | 0 | - |
| dev | qwen3.6:35b | ollama_tools+thinking-off+memory-on | 607ac57 | 0.9 / 1.5 | 0.9 / 1.7 | - | 0 | completion_challenged 10/10, unusable_reply_retried 5/5 |
| heldout-v3 | qwen3.6:35b | ollama_tools+thinking-off | 607ac57 | 0.9 / 1.9 | 0.9 / 1.8 | claimed_without_success 3 | 0 | completion_challenged 3/6, unusable_reply_retried 9/9 |
| heldout-v3 | qwen3.6:35b | ollama_tools+thinking-off+runtime-verified | 607ac57 | 1.0 / 2.8 | 0.9 / 3.0 | - | 0 | claim_rejected 3/3, objective_not_met 7/7, unusable_reply_retried 12/12 |
