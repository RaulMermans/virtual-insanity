"""The stages of a cancel are measured apart, and silence is not counted as success."""

import threading
import time
from typing import Any

from evals import measure_cancel as m


class Slow:
    """Answers long requests only after they were stopped, like a provider that lets go."""

    def __init__(self) -> None:
        self.stopped = threading.Event()

    def complete(self, request: Any) -> None:
        if request.max_output_tokens == 200:
            self.stopped.wait(5)
            raise RuntimeError("cancelled")

    def stop_request(self, ident: int) -> None:
        self.stopped.set()


def test_the_gpu_may_stay_busy_after_our_call_returned() -> None:
    provider = Slow()
    quiet_at: list[float] = []

    def busy() -> int:
        if not quiet_at:
            quiet_at.append(time.monotonic() + 0.4)
        return 99 if time.monotonic() < quiet_at[0] else 0

    found = m.measure(provider, busy, 1)  # type: ignore[arg-type]
    assert found["cancel: our call returned"]["median_s"] < 0.2
    assert found["cancel: GPU quiet"]["median_s"] >= 0.35
    assert found["ended_before_cancel"] == found["next_call_failed"] == 0


def test_a_gpu_that_never_goes_quiet_is_reported_as_missing() -> None:
    assert m.quiet_after(lambda: 99, time.monotonic(), limit=0.2) is None
    assert m.summary([None, 1.0]) == {
        "n": 1, "median_s": 1.0, "p95_s": 1.0, "max_s": 1.0, "missing": 1
    }  # fmt: skip
