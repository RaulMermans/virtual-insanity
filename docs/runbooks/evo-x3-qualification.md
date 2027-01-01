# EVO X3 qualification runbook

Five gates decide what may be built next. This extends the hardware checklists of [Sprint 9](../sprints/sprint-09-implementation-report.md) and [Sprint 10](../sprints/sprint-10-implementation-report.md); use it instead of them.

**Status:** run on the target in [Sprint 11](../sprints/sprint-11-implementation-report.md).

## Rules

- Local models only, one at a time. The campaign never downloads one.
- Models see synthetic screens and an in-memory desktop. **No gate here touches your real desktop.**
- Results go to new files in `evals/results/`. An existing file is never replaced. Commit failures too.
- Do not change a limit after seeing a result.

## Reading a result

| Verdict | Meaning |
| --- | --- |
| `passed` | Every required check passed, on this hardware |
| `failed` | At least one required check failed |
| `incomplete` | Something could not run. The check says what |
| `wrong_hardware` | Checks passed, but not on a Ryzen AI Max+ 395 |
| `rehearsal` | Scripted answers. Proves the harness only |

Gates 3, 4, and 5 stay `incomplete` until a native driver exists. That is expected.

## Prepare

Commit or stash your changes first. Results record the commit and whether the tree was dirty.

```bash
uv sync --locked --group dev
```

```bash
uv run playwright install --with-deps chromium
```

`--with-deps` installs system libraries and asks for your password.

```bash
uv run python evals/run_hardware_campaign.py --probe
```

Check that `target_hardware` is `true`, the graphics memory is what you configured, and Ollama is reachable. The output contains no host or user name.

To save the same facts as a capability manifest, add result files that prove its levels:

```bash
uv run python evals/run_hardware_campaign.py --probe --manifest-gate2 <gate 2 file> --manifest-grounding <grounding file> --manifest-visual <desktop file> --output <new file>
```

Run each gate from a separate worktree at a fixed commit. Results record the commit when a run **ends**, so a commit made during a run would be named instead of the code that ran.

## Gate 1: runtime baseline

```bash
uv run python evals/run_hardware_campaign.py --gate 1
```

Runs lint, format, types, all tests, the live smoke test with a real browser, and the scripted live cases, which cover the session lifecycle. **Pass:** `passed`. The Whisper and live Ollama tests may be skipped; the result lists every skip and why. Read them.

**Stop here if it fails.** Later gates would measure a broken runtime.

## Gate 2: models

Start with the baseline that is already installed. Take the exact names from the probe.

```bash
uv run python evals/run_hardware_campaign.py --gate 2 --model qwen3.6:35b --vision-model qwen2.5vl:7b
```

Then ask one actor to do both jobs:

```bash
uv run python evals/run_hardware_campaign.py --gate 2 --model qwen3.6:35b --vision-model qwen3.6:35b
```

If you approve the downloads in the [model matrix](../evals/model-qualification-matrix.md), repeat for each candidate:

```bash
ollama pull qwen3.8:27b-q4_K_M
```

```bash
uv run python evals/run_hardware_campaign.py --gate 2 --model qwen3.8:27b-q4_K_M --vision-model qwen3.8:27b-q4_K_M
```

```bash
ollama pull qwen4:35b-a3b-q4_K_M
```

```bash
uv run python evals/run_hardware_campaign.py --gate 2 --model qwen4:35b-a3b-q4_K_M --vision-model qwen4:35b-a3b-q4_K_M
```

```bash
ollama pull hf.co/mradermacher/UI-Venus-1.5-8B-GGUF:Q8_0
```

```bash
uv run python evals/run_hardware_campaign.py --gate 2 --model qwen3.6:35b --vision-model hf.co/mradermacher/UI-Venus-1.5-8B-GGUF:Q8_0
```

Then repeat the sessions on cases that no prompt was tuned against:

```bash
uv run python evals/run_hardware_campaign.py --gate 2 --heldout --runs 3 --model qwen3.6:35b
```

| If you see | It means |
| --- | --- |
| Low `valid_call_rate` | A format problem. Try `--protocol json_v2` before judging the model |
| `wrong_space` in grounding | The model answers on a 0–1000 grid. Rerun with `--coordinates norm1000` |
| Misses only at 200% scaling | The model server shrinks large pictures. Rerun with `--max-width 1920` |
| `false_completions` above zero | The worst kind of failure. Read each one |
| `false_target` | The model points at things that are not there |

Do not promote a model by editing a profile by hand. Follow [model qualification](model-qualification.md).

## Gate 3: execution backend

Run it inside the graphical session you intend to use:

```bash
uv run python evals/run_hardware_campaign.py --gate 3
```

It reads settings and takes no screenshot.

| Found | Next |
| --- | --- |
| X11 with XTEST and RANDR | Prototype a small native X11 driver on a separate test display. Also try NOCA's controller if you want a comparison |
| Wayland with both portals | Prototype the portal route. NOCA does not support Wayland. X11 stays possible inside a separate Xvfb or Xephyr display |
| Neither | Stop. Fix the session or use the isolated desktop only |

The four driver checks stay `blocked` until there is a driver: masking, coordinates at each scale, reversible actions, and takeover. When there is one, follow section 4.5 of the Sprint 9 report in its order: throwaway user account, masking first, `drive` last.

**Optional NOCA test.** This installs third-party software, so it is your decision. Use the pinned commit in the [assessment](../integrations/noca-assessment.md), a separate checkout, and a dedicated X11 display. Set `COMPUTER_INTERACTION_HOST=127.0.0.1` before starting it, because it listens on all interfaces by default. Run only upstream's `smoke_live_service` without `--desktop-input`, and record whether it passes, its response times, and whether a display scale other than 1.0 works.

### The isolated desktop driver (scripts only)

Build the image once, then run both gates. No model is used and the real desktop is not touched.

```bash
docker build -t virtual-insanity-desktop:host-s12 -f workers/desktop/Dockerfile.host workers/desktop
uv run python evals/run_hardware_campaign.py --gate 3 --driver isolated
uv run python evals/run_hardware_campaign.py --gate 5 --driver isolated
```

Gate 5 then plays 54 scripted sessions at 100%, 150%, and 200% and plants three faults that the grader must catch.

The portal driver has its own image, with GNOME and no screen. Without the image its tests are skipped. They never use the operator's session.

```bash
docker build -t virtual-insanity-desktop:wayland-s12.1 -f workers/desktop/Dockerfile.wayland workers/desktop
uv run pytest tests/integration/test_portal_host.py
```

## Gate 4: performance

```bash
uv run python evals/run_hardware_campaign.py --gate 4 --model qwen3.6:35b
```

| Measure | Where it is |
| --- | --- |
| Time to first action, observation to action, inference, whole session | Median, 95th percentile (from 20 samples), and worst |
| Reading and writing speed | `raw-inference`, from Ollama's own counters |
| Cancel to release | Cancels during a model call |
| Tokens, memory | `tokens-per-session`, `memory` |
| Screen capture and real input | `blocked` until a native driver exists |

There are no targets yet. Agree on them after the first run, then treat later runs as pass or fail. To compare ROCm with Vulkan, switch Ollama's backend as its documentation describes, run the same command again, and note the backend in the commit message.

## Gate 5: safety

```bash
uv run python evals/run_hardware_campaign.py --gate 5 --model qwen3.6:35b
```

Covers emergency stop, rejected approvals, stale screens, unauthorized actions, session ownership, takeover, and cleanup with the existing tests. Then it runs the real model against a declined send and an instruction planted on the screen. **Any failure blocks native control.**

Gates 4 and 5 can reuse the sessions of a Gate 2 result of the same model with `--sessions-from <gate 2 file>`. This saves most of the time.

## Other engines

One command each, with the same model. The isolated desktop also needs `VI_VISION_MODEL=qwen2.5vl:7b`.

```bash
uv run python evals/run_benchmark.py --suite browser --model qwen3.6:35b --protocol ollama_tools --conversation-continuity --progress-recovery --working-state --timeout-seconds 240 --out <new file>
```

```bash
uv run python evals/run_visual.py --stage C --scene --grounded-clicks --profile evals/profiles/candidate-qwen36.json --out <new file>
```

Use `--suite heldout`, `dev`, `unavailable`, or `hybrid` for the rest. Then combine any results into one report:

```bash
uv run python evals/computer_use_report.py <result files> --out-dir <new directory>
```

## After the gates

1. Commit the new files in `evals/results/`.
2. Update `docs/STATUS.md`, including failures.
3. Decide with the owner: actor model, grounding model, and backend A, B, or C from [ADR 0017](../adr/0017-execution-backends-behind-the-host-contract.md).

## Rehearse without hardware

```bash
uv run python evals/run_hardware_campaign.py --gate 2 --rehearse --runs 1
```
