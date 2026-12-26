"""Result schema for the hardware campaign. A result says what ran, where, and how it ended."""

from __future__ import annotations

import statistics
from collections.abc import Sequence
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

SCHEMA_VERSION = 1
MIN_LATENCY_SAMPLES = 20  # Agreed in the Sprint 9 checklist.


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Status(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    MEASURED = "measured"  # A number with no agreed target. Never a pass.
    SKIPPED = "skipped"  # Left out by the operator or missing an optional input.
    BLOCKED = "blocked"  # Cannot run here. The reason says what is missing.


class Verdict(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    INCOMPLETE = "incomplete"
    REHEARSAL = "rehearsal"  # Scripted output. Proves the harness, not a model.
    WRONG_HARDWARE = "wrong_hardware"


class Check(_Record):
    id: str
    status: Status
    required: bool = True
    detail: str = ""
    data: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def explained(self) -> Self:
        if self.status not in {Status.PASSED, Status.MEASURED} and not self.detail:
            raise ValueError("a check that did not pass needs a detail")
        return self


class Latency(_Record):
    samples: int
    median_ms: float
    p95_ms: float | None  # None below MIN_LATENCY_SAMPLES, where it would only be the worst.
    worst_ms: float


class GateResult(_Record):
    schema_version: Literal[1] = SCHEMA_VERSION
    gate: int = Field(ge=1, le=5)
    name: str
    rehearsal: bool
    started_at: datetime
    finished_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    environment: dict[str, Any]
    models: dict[str, Any] = Field(default_factory=dict)
    settings: dict[str, Any] = Field(default_factory=dict)
    checks: list[Check]
    verdict: Verdict = Verdict.INCOMPLETE

    @model_validator(mode="after")
    def judged(self) -> Self:
        """The verdict follows from the checks, so a caller cannot claim one."""

        object.__setattr__(self, "verdict", self._judge())
        return self

    def _judge(self) -> Verdict:
        required = [check.status for check in self.checks if check.required]
        if Status.FAILED in required:
            return Verdict.FAILED
        if self.rehearsal:
            return Verdict.REHEARSAL
        if not required or set(required) & {Status.SKIPPED, Status.BLOCKED}:
            return Verdict.INCOMPLETE
        if not self.environment.get("target_hardware"):
            return Verdict.WRONG_HARDWARE
        return Verdict.PASSED


def summarize(samples_ms: Sequence[float]) -> Latency | None:
    if not samples_ms:
        return None
    ordered = sorted(samples_ms)
    enough = len(ordered) >= MIN_LATENCY_SAMPLES
    return Latency(
        samples=len(ordered),
        median_ms=round(statistics.median(ordered), 1),
        p95_ms=round(statistics.quantiles(ordered, n=20)[-1], 1) if enough else None,
        worst_ms=round(ordered[-1], 1),
    )


def write_result(result: GateResult, path: Path) -> None:
    """Create a new file. An existing result is history and is never replaced."""

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        handle.write(result.model_dump_json(indent=2) + "\n")
