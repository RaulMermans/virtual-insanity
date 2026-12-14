from __future__ import annotations

import json
from pathlib import Path

from evals.run_gaia import _submit_only


def test_submit_only_does_not_post_without_approval(tmp_path: Path) -> None:
    preview = {
        "username": "operator",
        "agent_code": "https://huggingface.co/spaces/example/virtual-insanity/tree/main",
        "answers": [{"task_id": "aaaaaaaa", "submitted_answer": "Au"}],
    }
    path = tmp_path / "submission-preview.json"
    path.write_text(json.dumps(preview), encoding="utf-8")
    path.with_name("run-config.json").write_text(
        json.dumps({"fingerprint": "abc"}), encoding="utf-8"
    )
    report = _submit_only(path, approve=False)
    assert report["submitted"] is False
    assert report["task_count"] == 1
    assert "scoring endpoint not called" in str(report.get("blocked"))
