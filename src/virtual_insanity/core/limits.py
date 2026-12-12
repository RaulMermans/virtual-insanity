"""Monotonic deadlines and execution budgets."""

from __future__ import annotations

import time

from virtual_insanity.core.errors import BudgetExceededError


def deadline_monotonic(timeout_seconds: float) -> float:
    return time.monotonic() + timeout_seconds


def remaining_seconds(deadline: float) -> float:
    return deadline - time.monotonic()


def ensure_deadline(deadline: float) -> float:
    left = remaining_seconds(deadline)
    if left <= 0:
        raise BudgetExceededError("mission deadline exceeded")
    return left


def bounded_timeout(requested: float, deadline: float) -> float:
    left = ensure_deadline(deadline)
    timeout = min(requested, left)
    if timeout <= 0:
        raise BudgetExceededError("mission deadline exceeded")
    return timeout
