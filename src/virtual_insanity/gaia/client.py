"""Scoring-service client. Answers are never used as agent tools."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from virtual_insanity.core.errors import ConfigurationError
from virtual_insanity.research.http import retrieve, retrieve_json

DEFAULT_SCORING_URL = "https://agents-course-unit4-scoring.hf.space"
OFFICIAL_SPACE_SOURCE = "https://huggingface.co/spaces/RaulMermans/virtual-insanity/tree/main"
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
    from virtual_insanity.gaia.attachments import fetch_attachment

    return fetch_attachment(task_id, filename, timeout_seconds=timeout_seconds).data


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


def preview_content_hash(preview: SubmissionPreview, *, fingerprint: str) -> str:
    payload = {
        "fingerprint": fingerprint,
        "username": preview.username,
        "agent_code": preview.agent_code,
        "answers": [item.model_dump() for item in preview.answers],
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def validate_submission_preview(
    preview: SubmissionPreview,
    *,
    fingerprint: str,
    expected_hash: str,
    expected_username: str,
    expected_agent_code: str,
    expected_task_ids: list[str],
    expected_task_count: int = 20,
) -> None:
    if not expected_hash.strip() or not expected_username.strip():
        raise ConfigurationError(
            "submit requires an independently supplied preview hash and operator identity"
        )
    actual = preview_content_hash(preview, fingerprint=fingerprint)
    if actual != expected_hash.strip().lower() and actual != expected_hash.strip():
        raise ConfigurationError("submission preview hash mismatch")
    if preview.username != expected_username.strip():
        raise ConfigurationError("submission username does not match the approved identity")
    if preview.agent_code != expected_agent_code.strip():
        raise ConfigurationError("agent_code is not the approved Space URL")
    if expected_agent_code.strip() != OFFICIAL_SPACE_SOURCE:
        raise ConfigurationError("approved Space URL is not the official course Space")
    ids = [item.task_id for item in preview.answers]
    if len(ids) != expected_task_count or len(expected_task_ids) != expected_task_count:
        raise ConfigurationError("submission task count does not match the official set")
    if len(ids) != len(set(ids)):
        raise ConfigurationError("submission contains duplicate task ids")
    if ids != list(expected_task_ids):
        raise ConfigurationError("submission task ids do not match the official set")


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
