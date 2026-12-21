from __future__ import annotations

import json
from pathlib import Path

import pytest
from evals.run_gaia import _submit_only

from virtual_insanity.core.errors import ConfigurationError
from virtual_insanity.gaia.client import OFFICIAL_SPACE_SOURCE


def test_submit_only_does_not_post_without_approval(tmp_path: Path) -> None:
    preview = {
        "username": "operator",
        "agent_code": OFFICIAL_SPACE_SOURCE,
        "answers": [{"task_id": "aaaaaaaa", "submitted_answer": "Au"}],
    }
    path = tmp_path / "submission-preview.json"
    path.write_text(json.dumps(preview), encoding="utf-8")
    path.with_name("run-config.json").write_text(
        json.dumps({"fingerprint": "abc", "preview_hash": "deadbeef"}), encoding="utf-8"
    )
    report = _submit_only(
        path,
        approve=False,
        expected_hash="deadbeef",
        expected_username="operator",
        expected_agent_code=OFFICIAL_SPACE_SOURCE,
    )
    assert report["submitted"] is False
    assert report["task_count"] == 1
    assert "scoring endpoint not called" in str(report.get("blocked"))


def test_submit_only_requires_independent_hash(tmp_path: Path) -> None:
    preview = {
        "username": "operator",
        "agent_code": OFFICIAL_SPACE_SOURCE,
        "answers": [{"task_id": "aaaaaaaa", "submitted_answer": "Au"}],
    }
    path = tmp_path / "submission-preview.json"
    path.write_text(json.dumps(preview), encoding="utf-8")
    path.with_name("run-config.json").write_text(
        json.dumps({"fingerprint": "abc", "preview_hash": "from-sidecar"}), encoding="utf-8"
    )
    with pytest.raises(ConfigurationError, match="independently supplied"):
        _submit_only(
            path,
            approve=True,
            expected_hash="",
            expected_username="operator",
            expected_agent_code=OFFICIAL_SPACE_SOURCE,
        )


def test_submit_only_refuses_duplicate_receipt(tmp_path: Path) -> None:
    preview = {
        "username": "operator",
        "agent_code": OFFICIAL_SPACE_SOURCE,
        "answers": [{"task_id": "aaaaaaaa", "submitted_answer": "Au"}],
    }
    path = tmp_path / "submission-preview.json"
    path.write_text(json.dumps(preview), encoding="utf-8")
    path.with_name("run-config.json").write_text(
        json.dumps({"fingerprint": "abc", "preview_hash": "deadbeef", "submitted": False}),
        encoding="utf-8",
    )
    path.with_name("submission-receipt.json").write_text(
        json.dumps({"submitted": True}), encoding="utf-8"
    )
    with pytest.raises(ConfigurationError, match="duplicate"):
        _submit_only(
            path,
            approve=True,
            expected_hash="deadbeef",
            expected_username="operator",
            expected_agent_code=OFFICIAL_SPACE_SOURCE,
        )
