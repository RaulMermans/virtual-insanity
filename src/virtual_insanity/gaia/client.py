"""Scoring-service client. Answers are never used as agent tools."""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import quote

from pydantic import BaseModel, ConfigDict, Field, field_validator

from virtual_insanity.core.errors import ConfigurationError, ToolError
from virtual_insanity.research.http import retrieve, retrieve_json

DEFAULT_SCORING_URL = "https://agents-course-unit4-scoring.hf.space"
ALLOWED_QUESTION_KEYS = frozenset({"task_id", "question", "Level", "file_name", "level"})


class GaiaQuestion(BaseModel):
    model_config = ConfigDict(extra="ignore")

    task_id: str = Field(min_length=8, max_length=128)
    question: str = Field(min_length=1, max_length=16_384)
    file_name: str | None = None
    level: int | str | None = Field(default=None, alias="Level")

    @field_validator("task_id")
    @classmethod
    def task_id_safe(cls, value: str) -> str:
        text = value.strip()
        if "/" in text or ".." in text or "\\" in text:
            raise ValueError("task_id must not contain path elements")
        return text


class SubmissionAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: str
    submitted_answer: str


class SubmissionPreview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str
    agent_code: str
    answers: list[SubmissionAnswer]


def scoring_base_url() -> str:
    import os

    return (os.environ.get("VI_GAIA_SCORING_URL") or DEFAULT_SCORING_URL).rstrip("/")


def fetch_questions(*, timeout_seconds: float = 30.0) -> list[GaiaQuestion]:
    payload = retrieve_json(f"{scoring_base_url()}/questions", timeout_seconds=timeout_seconds)
    if not isinstance(payload, list):
        raise ConfigurationError("GAIA questions payload is not a list")
    questions: list[GaiaQuestion] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        cleaned = {key: item[key] for key in item if key in ALLOWED_QUESTION_KEYS}
        questions.append(GaiaQuestion.model_validate(cleaned))
    if not questions:
        raise ConfigurationError("GAIA questions list is empty")
    return questions


def download_task_file(
    task_id: str,
    *,
    timeout_seconds: float = 60.0,
    filename: str | None = None,
) -> bytes:
    from pathlib import Path

    from virtual_insanity.workspace import FORMAT_LIMITS

    safe = quote(task_id, safe="-_.")
    suffix = Path(filename or "").suffix.lower()
    max_bytes = FORMAT_LIMITS.get(suffix, 2_000_000)
    retrieved = retrieve(
        f"{scoring_base_url()}/files/{safe}",
        timeout_seconds=timeout_seconds,
        max_bytes=max_bytes,
        require_complete=True,
        allow_redirects=True,
    )
    if not retrieved.body:
        raise ToolError("GAIA file was empty", code="tool_error")
    return retrieved.body


def build_submission_preview(
    *,
    username: str,
    agent_code: str,
    answers: list[dict[str, str]],
) -> SubmissionPreview:
    if not username.strip():
        raise ConfigurationError("submission username is required")
    if len(agent_code.strip()) < 10:
        raise ConfigurationError("agent_code must point at public Space source")
    parsed = [SubmissionAnswer.model_validate(item) for item in answers]
    return SubmissionPreview(
        username=username.strip(), agent_code=agent_code.strip(), answers=parsed
    )


def submit_answers(
    preview: SubmissionPreview, *, approved: bool, timeout_seconds: float = 60.0
) -> dict[str, Any]:
    if not approved:
        raise ConfigurationError("official GAIA submit requires explicit operator approval")
    payload = json.dumps(preview.model_dump()).encode("utf-8")
    retrieved = retrieve(
        f"{scoring_base_url()}/submit",
        timeout_seconds=timeout_seconds,
        method="POST",
        body=payload,
        max_bytes=64_000,
        allow_redirects=False,
        require_complete=True,
    )
    try:
        parsed: Any = json.loads(retrieved.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ConfigurationError("GAIA submit returned non-json") from exc
    if not isinstance(parsed, dict):
        raise ConfigurationError("GAIA submit returned an unexpected payload")
    return parsed
