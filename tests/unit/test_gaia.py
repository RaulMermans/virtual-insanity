from __future__ import annotations

import pytest
from pydantic import ValidationError

from virtual_insanity.core.errors import ConfigurationError
from virtual_insanity.gaia.client import GaiaQuestion, build_submission_preview, submit_answers


def test_question_rejects_path_task_id() -> None:
    with pytest.raises(ValidationError):
        GaiaQuestion(task_id="../secrets", question="q")


def test_submission_preview_requires_code_link() -> None:
    with pytest.raises(ConfigurationError):
        build_submission_preview(username="raul", agent_code="x", answers=[])
    preview = build_submission_preview(
        username="raul",
        agent_code="https://huggingface.co/spaces/example/tree/main",
        answers=[{"task_id": "abcd1234-task", "submitted_answer": "Au"}],
    )
    assert preview.answers[0].submitted_answer == "Au"


def test_submit_requires_operator_approval() -> None:
    preview = build_submission_preview(
        username="raul",
        agent_code="https://huggingface.co/spaces/example/tree/main",
        answers=[{"task_id": "abcd1234-task", "submitted_answer": "Au"}],
    )
    with pytest.raises(ConfigurationError, match="operator"):
        submit_answers(preview, approved=False)
