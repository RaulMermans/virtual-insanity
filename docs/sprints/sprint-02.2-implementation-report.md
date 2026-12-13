# Sprint 2.2 implementation report

## 1. Reproduced failures and root causes

Sprint 2.1 (`qwen3-coder:30b`, digest `06c1097efce0431c…`, JSON protocol) recorded 12/20 development success. This sprint reproduced the five highlighted failures with opt-in local diagnostics (`--diagnostics-dir`, not in Git).

Ollama **0.40.15**. `qwen3-coder:30b`, `qwen3.5:4b`, and `qwen3.6:35b` advertise `tools`. Sampling: temperature **0**; seed **not** passed to the provider (unknown, not claimed).

| Task | Sprint 2.1 | Root cause (diagnostics, not just terminal codes) |
| --- | --- | --- |
| `csv-sum-2024` / `csv-strongest-2024` | fail | Truncated tool cards hid `where.op` enums and nested `aggregate`. Models invented SQL-like args or invalid ops; recovery exhausted. |
| `file-discover` | fail | After a successful `workspace_list`, the model repeated empty `workspace_list` (stall) instead of finishing with the count. Later runs often listed correctly but finished with a sentence (`There are 2…`) that the numeric grader rejects. |
| `artifact-hello` | fail | Description said `args: path`; schema requires `relative_path`. |
| `financial-analysis-live` | fail | Tools often computed 350/445/27.14/Software, then wrote synonym keys (`year_over_year_growth`) instead of named fields. Earlier runs also stalled on repeated CSV queries. |

Protocol A on this branch already used the corrected descriptions (shared `ToolSpec` text). CSV and artifact then **passed**; file-discover still stalled; financial still used the wrong JSON keys until the live objective named the fields.

## 2. Before/after tool-interface examples

**Before (`json_v1` card for `csv_query`):** `properties.where` collapsed to `array`; no `op` enum; no nested `aggregate.fn`. Global `arguments` was an unconstrained object.

**After (`json_v2` / native parameters):** inlined schema with `where.items.properties.op.enum = eq|ne|gt|lt|ge|le|contains` and `aggregate.fn = sum|avg|min|max|count`. Example uses synthetic `region=nordland` / `qty` (not benchmark answers).

**`artifact_write`:** description now requires `relative_path` (not `path`). Invalid args return `invalid tool arguments: relative_path: Field required` without rewriting `path` → `relative_path`.

Native tool calls are translated into the existing `ModelCompletion` action contract. The provider never executes tools.

## 3. Protocol comparison by task

Same model digest, temperature 0, max-steps 16, timeout 180s. First five-task pass (financial objective not yet naming fields):

| Task | A `json_v1` | B `json_v2` | C `ollama_tools` |
| --- | --- | --- | --- |
| csv-sum-2024 | pass | pass | pass |
| csv-strongest-2024 | pass | pass | pass |
| file-discover | fail (stall) | fail (stall) | fail (sentence answer) |
| artifact-hello | pass | pass | pass |
| financial-analysis-live | fail (wrong keys) | fail (wrong keys) | **pass** |

After naming JSON fields in the live financial objective (keys only, not values) and stall error detail:

- B financial **pass**; file-discover finished with a sentence (still fail).
- C financial **pass** (repeat).

C had no recovery exhaustion on the five-task set and is the strongest protocol for this model.

## 4. Live financial results

- Scripted runtime path: still `completed` / `unverifiable`; independent grader **pass** (named fields present).
- Live `financial-analysis-live` on **qwen3-coder:30b** + `ollama_tools`: **pass** (named artifact fields + CSV evidence). Repeat after the format-hint prompt also **pass**.
- Same mission on **qwen3.5:4b** + `ollama_tools`: **fail** (`recovery_exhausted`, unauthorized tool names).
- Runtime verification was **not** enabled; `false_positive_verification_rate` is **unknown**, not zero.

## 5. Held-out results

**qwen3-coder:30b** + `ollama_tools`:

| Task | Result |
| --- | --- |
| heldout-arith | pass |
| heldout-lookup | pass |
| heldout-csv-2024 | **pass** (was fail in 2.1) |
| heldout-json | pass |
| heldout-financial | **fail** — values 240/350/45.83/Services were produced under synonym keys (`year_over_year_growth_percent`, `strongest_2024_segment`) |

**qwen3.5:4b** held-out CSV **pass**; held-out financial **fail** (recovery exhausted).

## 6. Remaining failure patterns

- Finish **formatting**: extra words vs “only the number/name”. Isolated reruns with a stricter finish instruction recovered several 30B misses; the frozen 20-task C run is still **15/20**.
- Held-out financial **key naming** vs grader `FINANCIAL_FIELDS`.
- Small-model native calling: 4B proposes unregistered names and exhausts recovery on multi-step finance.
- `pdf-extract` sometimes followed by unauthorized repeats (unstable).
- Token totals remain **unknown**.
- Experimental working state is implemented and off by default; not isolated in a full suite (protocol change already moved CSV/finance).

## 7. Recommended model and protocol

**qwen3-coder:30b** (`06c1097efce0431c…`) with **`--protocol ollama_tools`**. Default config stays `json_v2` so experiments do not silently switch. `json_v2` is the fallback JSON protocol. Do not use 35B until a dedicated C run exists; it was not re-run (cost). 4B native tools reached **16/20** on development but failed live finance.

Sampling recorded: `temperature=0`, `seed_passed_to_provider=false`.

## 8. Readiness for Sprint 3

**Do not start Sprint 3.** Live finance succeeded on 30B native tools; held-out CSV succeeded; held-out finance and a stable **16/20** on the recommended 30B full suite did not. Browser autonomy still requires reliable finish formatting and named-field artifacts on held-out data.

## Git / version

Branch `sprint/02.2-tool-intelligence`, version **0.2.2**. Sprint 2.1 result files kept. Grader version `competence-v1-r2`. Diagnostics stay local. No push.
