from __future__ import annotations

import time

import pytest

from virtual_insanity.core.errors import BudgetExceededError
from virtual_insanity.core.limits import bounded_timeout, deadline_monotonic, ensure_deadline


def test_deadline_expires() -> None:
    deadline = deadline_monotonic(-0.01)
    with pytest.raises(BudgetExceededError, match="deadline"):
        ensure_deadline(deadline)


def test_bounded_timeout_uses_remaining(monkeypatch: pytest.MonkeyPatch) -> None:
    current = {"t": 100.0}

    def fake_monotonic() -> float:
        return current["t"]

    monkeypatch.setattr(time, "monotonic", fake_monotonic)
    deadline = 100.4
    assert bounded_timeout(30.0, deadline) == pytest.approx(0.4)
