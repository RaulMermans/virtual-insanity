from __future__ import annotations

import pytest

from virtual_insanity.core.errors import ConfigurationError, ToolError
from virtual_insanity.gaia.attachments import resolve_hub_path
from virtual_insanity.gaia.client import (
    SubmissionAnswer,
    SubmissionPreview,
    preview_content_hash,
    validate_submission_preview,
)


def test_hub_path_resolves_validation_attachment() -> None:
    tree = [
        "2023/validation/abc.png",
        "2023/test/abc.png",
        "2023/validation/metadata.jsonl",
    ]
    assert resolve_hub_path("abc.png", tree) == "2023/validation/abc.png"


def test_hub_path_rejects_metadata_tables() -> None:
    with pytest.raises(ToolError):
        resolve_hub_path("metadata.jsonl", ["2023/validation/metadata.jsonl"])


def test_hub_path_rejects_ambiguous_names() -> None:
    tree = ["2023/validation/dup.csv", "2023/validation/nested/dup.csv"]
    with pytest.raises(ToolError):
        resolve_hub_path("dup.csv", tree)


def test_submission_preview_hash_mismatch() -> None:
    preview = SubmissionPreview(
        username="RaulMermans",
        agent_code="https://huggingface.co/spaces/RaulMermans/virtual-insanity/tree/main",
        answers=[SubmissionAnswer(task_id="a" * 8, submitted_answer="1")],
    )
    digest = preview_content_hash(preview, fingerprint="abc")
    space = "https://huggingface.co/spaces/RaulMermans/virtual-insanity/tree/main"
    ids = ["a" * 8]
    with pytest.raises(ConfigurationError):
        validate_submission_preview(
            preview,
            fingerprint="abc",
            expected_hash="0" * 64,
            expected_username="RaulMermans",
            expected_agent_code=space,
            expected_task_ids=ids,
            expected_task_count=1,
        )
    validate_submission_preview(
        preview,
        fingerprint="abc",
        expected_hash=digest,
        expected_username="RaulMermans",
        expected_agent_code=space,
        expected_task_ids=ids,
        expected_task_count=1,
    )
    with pytest.raises(ConfigurationError, match="approved identity"):
        validate_submission_preview(
            preview,
            fingerprint="abc",
            expected_hash=digest,
            expected_username="someone-else",
            expected_agent_code=space,
            expected_task_ids=ids,
            expected_task_count=1,
        )
