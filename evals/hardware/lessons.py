"""Picks reviewed guidance for the memory-on arm of the experiment. Never used by the runtime."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from virtual_insanity import __version__
from virtual_insanity.models.base import (
    ModelCompletion,
    ModelProvider,
    ModelProviderDescriptor,
    ModelRequest,
)

LESSONS = Path(__file__).resolve().parents[1] / "computer_use/v3/lessons.json"


def select(
    model: str,
    *,
    engine: str = "simulated desktop",
    version: str = __version__,
    today: date | None = None,
) -> list[dict[str, Any]]:
    """Guidance in scope for this model, engine, and version, neither withdrawn nor expired."""

    record = json.loads(LESSONS.read_text(encoding="utf-8"))
    return [
        lesson
        for lesson in record["lessons"]
        if lesson["kind"] == "guidance"
        and lesson["status"] != "rejected"
        and lesson["superseded_by"] is None
        and model in lesson["applies_to"]["models"]
        and engine == lesson["applies_to"]["engine"]
        and version in lesson["runtime_versions"]
        and (today or date.today()) <= date.fromisoformat(lesson["expires"])
    ]


class WithLessons:
    """Adds the selected guidance to the objective, and changes nothing else."""

    def __init__(self, inner: ModelProvider, lessons: list[dict[str, Any]]) -> None:
        self._inner = inner
        self._text = "\n".join(f"- {lesson['guidance']}" for lesson in lessons)

    def describe(self) -> ModelProviderDescriptor:
        return self._inner.describe()

    def complete(self, request: ModelRequest) -> ModelCompletion:
        objective = f"{request.objective}\n\nReviewed notes from earlier runs:\n{self._text}"
        return self._inner.complete(request.model_copy(update={"objective": objective}))
