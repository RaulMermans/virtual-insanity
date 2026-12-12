# Sprint 2.1 implementation report

## 1. Starting repository state

- Branch: `sprint/02-programmatic-execution` at `bda68e9`, tracking origin, **clean working tree**.
- Version 0.2.0. Sprint 2 already committed. No uncommitted Sprint 2 diff.
- New branch: `sprint/02.1-agent-reliability` (not pushed).
- Remotes: GitHub origin only. No push, publish, or deploy.

## 2. Confirmed defects and reproduced evidence

1. **Unrelated observation → verified.** `answer_supported_by_observations` treated any matching value in any successful tool output as proof. A calculator result of `999` plus answer `578` could verify an unrelated question.
2. **Checksum-valid artifact → verified.** `verify_finish` set `supported = True` whenever `artifacts_ok` was true, ignoring content vs objective.
3. **Export overwrite / flatten.** `export_artifacts` used `Path(relative_path).name` and `write_bytes` without `O_EXCL`.
4. **Deadline after workspace prep** in `run_agent_mission`.
5. **ThreadPoolExecutor timeout** did not stop writers (Sprint 2 shortcut).

## 3. Root causes

- Verification used a **search** over tool payloads as an oracle.
- Artifact integrity was conflated with objective correctness.
- Export treated the output directory as a dump of basenames.
- Mission accounting started after I/O.
- In-process threads cannot be killed; late writes were possible.

## 4. Implemented fixes

- Trusted `AnswerAcceptance` / registered graders. No oracle → `completed` + `unverifiable`. Checksums recorded separately.
- Exclusive mission directories; run-id check; symlink/regular-file I/O with byte limits; export no-overwrite, no dest symlink, nested paths, partial-failure error.
- Deadline at intake; isolated processes for file/CSV/JSON/PDF/artifact tools; parent-only artifact commit; `close_workspace` in `finally`.
- `compact_observations` keeps scalars, ids, aggregations, errors, truncation flags.
- `select_tools` by policy, workspace, write permission; still authorize every action.
- Repeated-action proposals recover instead of immediately terminating.
- Competence v1, held-out financial CSV, independent graders, `evals/run_benchmark.py`.

## 5. Security regression results

Pytest security pack plus new export/workspace/isolation tests: **pass**. Doctor workspace probe uses a unique id (fixed reuse of `doctor01`). No private user files used.

## 6. Verification architecture

Separated: execution complete, answer generated, evidence grounded, artifact integrity, objective correct. `succeeded` still requires `verified`. Live competence runs do **not** attach acceptance, so they stay `unverifiable` even when independently graded OK. False-positive live `verified` rate measured **0**.

## 7. Context engineering

Replaced drop-all truncation with structured compression. Full observations remain in graph state; the model sees compact untrusted observations. `context.selected` traces item counts only.

## 8. Deterministic test results

`uv run pytest -q`: all collected tests passed except the live Ollama skip. `ruff`, `mypy src`, `vi-agent doctor`, dry-run smoke, `evals/run_programmatic.py` (`failed: 0`).

Scripted financial-analysis now expects `completed` / `unverifiable` (runtime-path). Independent grader still passes on the scripted artifact (`tests/eval/test_independent_graders.py`).

## 9. Scripted evaluation results

25 programmatic JSONL cases + agent-scripted suite: **pass** with trusted acceptance attached by the runner, not the model.

## 10. Live model comparison

Listed locally (no downloads): `hf-qwen3-0.6b-bf16:50968a4`, `qwen3.5:4b`, `qwen2.5-coder:7b`, `qwen3-coder:30b`, `qwen3.6:35b`, `glm-4.7-flash:q4km-hf`, `qwen3-embedding:0.6b`.

Provider: Ollama loopback, `format` JSON schema (`json_schema_format`). Token usage often unknown; totals **not** claimed.

| Model | Digest prefix | Dev 20-task graded | Live `verified` FP | Median latency | Notes |
| --- | --- | --- | --- | --- | --- |
| qwen3.5:4b | `d8b0f5e9760cd168` | ~12/20 (60%) on `--suite all` 14/26 | 0 | ~13s | Best small baseline |
| qwen3-coder:30b | `06c1097efce0431c` | **12/20 (60%)**; 15/26 including held-out | 0 | **~1.6s** | Best measured default |
| qwen3.6:35b | `a7eb95c53bcf96b4` | **2/20 (10%)** after stall-recovery fix | 0 | ~46s | Repeated invalid tools; not usable here |

CSV/PDF/financial multi-step tool use is the common failure. 35b did not beat 4b/30b on this JSON-action protocol.

## 11. Financial mission results

- Scripted path: completes, **not** runtime-verified; independent grader **pass**.
- Live `financial-analysis-live` on 4b/30b/35b: **fail** (`recovery_exhausted`). **No successful live financial mission.**

## 12. Held-out qualification results

On qwen3-coder:30b: arith, lookup, json **pass**; held-out CSV sum and held-out financial **fail**. Generalization of simple tools holds; file aggregation does not.

## 13. Recommended default model

**qwen3-coder:30b** (`digest` `06c1097efce0431c…`), based on 60% independent success and lowest latency among models that can complete tool-then-finish. Parameter count of 35b did not help. **Not competence-qualified** (target was 80% on 20 tasks).

## 14. Remaining failures and blockers

- Live CSV query argument recovery.
- Live financial + YoY missions.
- Declaring `unsupported` for browser/desktop.
- 35b JSON-schema tool loop quality.
- `python_execute` still blocked.
- Token totals unknown from the provider.

## 15. Acceptance gates

| Gate | Result |
| --- | --- |
| Existing regressions preserved (scripted financial verification changed with justification) | PASS |
| False-positive verification regressions | PASS |
| Unauthorized overwrite regressions | PASS |
| Symlink / path containment | PASS |
| Timeout / post-termination mutation | PASS |
| Independent graders | PASS |
| Local privacy boundaries | PASS |
| Mandatory quality checks | PASS |
| ≥80% live 20-task success | **FAIL** (best 60%) |
| Zero false-positive verified (adversarial + live) | PASS |
| Zero unauthorized writes | PASS |
| Successful live financial mission | **FAIL** |
| Held-out tasks correct | **FAIL** (partial: simple tasks only) |
| Browser/visual/python_execute | NOT APPLICABLE |

**Agent competence: not qualified.**

## 16. Git state

Branch `sprint/02.1-agent-reliability`, local only, version **0.2.1**. Uncommitted implementation. Not pushed.

## 17. Recommendation on Sprint 3

**Do not start Sprint 3 (browser autonomy).** Deterministic tests pass; live competence and live financial do not. Earn browser authority after a model can use workspace file tools reliably on held-out data.
