#!/usr/bin/env python3
"""What a cancel really stops, one stage at a time: our client, the GPU, and the next answer.

    uv run python evals/measure_cancel.py --provider ollama --model qwen3.6:35b --output <new file>

Needs the GPU for itself: work by another program counts as "still busy". The model stays loaded
afterwards, so GPU memory is recorded, not judged.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import statistics
import sys
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evals.computer_use_report import percentile
from virtual_insanity.models.base import ModelRequest
from virtual_insanity.models.halo import HaloProvider
from virtual_insanity.models.ollama import OllamaProvider

IDLE_PERCENT = 10
QUIET_SAMPLES = 5  # In a row, 50 ms apart.
WAIT_SECONDS = 60.0


def quiet_after(busy: Callable[[], int], start: float, limit: float = WAIT_SECONDS) -> float | None:
    """Seconds from ``start`` until the GPU went quiet and stayed so. None if it never did."""

    since, quiet = start, 0
    while time.monotonic() - start < limit:
        now = time.monotonic()
        if busy() > IDLE_PERCENT:
            quiet = 0
        else:
            since = now if quiet == 0 else since
            quiet += 1
            if quiet == QUIET_SAMPLES:
                return since - start
        time.sleep(0.05)
    return None


def summary(values: list[float | None]) -> dict[str, Any]:
    known = [value for value in values if value is not None]
    if not known:
        return {"n": 0, "median_s": None, "missing": len(values)}
    return {
        "n": len(known),
        "median_s": round(statistics.median(known), 3),
        "p95_s": round(percentile(known, 0.95) or 0.0, 3),
        "max_s": round(max(known), 3),
        "missing": len(values) - len(known),
    }


def request(text: str, tokens: int) -> ModelRequest:
    return ModelRequest(
        run_id="measure-cancel",
        objective=text,
        timeout_seconds=120,
        max_output_tokens=tokens,
        structured=True,
    )


def measure(
    provider: OllamaProvider,
    busy: Callable[[], int],
    runs: int,
    *,
    pause: float = 0.0,
    gpu_wait: float = WAIT_SECONDS,
) -> dict[str, Any]:
    client: list[float | None] = []
    gpu: list[float | None] = []
    ready: list[float | None] = []
    cut: list[dict[str, str | None]] = []
    too_early = failed = 0
    for run in range(runs):
        done = threading.Event()

        def answer(
            done: threading.Event = done,
            text: str = f"In your answer, count to 300 in words. Run {run}.",
        ) -> None:
            with contextlib.suppress(Exception):  # A cancelled call is expected to fail.
                provider.complete(request(text, 200))
            done.set()

        thread = threading.Thread(target=answer)
        thread.start()
        time.sleep(1.5)
        if done.is_set():
            too_early += 1
            thread.join()
            continue
        request_id = getattr(provider, "last_request_id", None)
        cut.append({"request_id": request_id, "disconnected_at": datetime.now(UTC).isoformat()})
        start = time.monotonic()
        assert thread.ident is not None
        provider.stop_request(thread.ident)
        client.append(time.monotonic() - start if done.wait(WAIT_SECONDS) else None)
        gpu.append(quiet_after(busy, start, gpu_wait))
        try:
            provider.complete(request("Finish now with the answer yes.", 60))
        except Exception:
            failed += 1
        ready.append(time.monotonic() - start)
        thread.join(WAIT_SECONDS)
        time.sleep(pause)
    return {
        "cancel: our call returned": summary(client),
        "cancel: GPU quiet": summary(gpu),
        "cancel: next answer received": summary(ready),
        "ended_before_cancel": too_early,
        "cancels": cut,
        "next_call_failed": failed,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    parser.add_argument("--provider", choices=("ollama", "halo"), required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--halo-token-file", type=Path)
    parser.add_argument("--runs", type=int, default=8)
    parser.add_argument("--pause", type=float, default=0.0, help="seconds between two cancels")
    parser.add_argument("--gpu-wait", type=float, default=WAIT_SECONDS)
    parser.add_argument("--output", type=Path, required=True, help="new file; never replaces one")
    args = parser.parse_args()
    sensor = next(iter(sorted(Path("/sys/class/drm").glob("card*/device/gpu_busy_percent"))), None)
    if sensor is None:
        raise SystemExit("this machine reports no GPU load")
    if args.output.exists():
        raise SystemExit("the output file exists")
    provider: OllamaProvider
    if args.provider == "halo":
        if args.halo_token_file is None:
            raise SystemExit("--provider halo needs --halo-token-file")
        provider = HaloProvider(args.model, token_file=args.halo_token_file, timeout_seconds=120)
    else:
        provider = OllamaProvider(
            args.model, timeout_seconds=60, action_protocol="ollama_tools", thinking=False
        )
    provider.complete(request("Finish now with the answer yes.", 60))  # Loads the model.
    found = measure(
        provider,
        lambda: int(sensor.read_text()),
        args.runs,
        pause=args.pause,
        gpu_wait=args.gpu_wait,
    )
    used = (sensor.parent / "mem_info_vram_used").read_text()
    result = {
        "provider": args.provider,
        "model": args.model,
        "gpu_memory_after_mib": int(used) // 2**20,
        **found,
    }
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
