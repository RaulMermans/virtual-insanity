from __future__ import annotations

from pathlib import Path

import pytest

from virtual_insanity.core.errors import ConfigurationError
from virtual_insanity.publishing import audit_staged, release_excludes, stage_from_git


def test_release_excludes_runtime_and_secrets() -> None:
    excluded = release_excludes()
    for token in (
        ".env",
        "traces",
        "workspaces",
        "gaia/manifest.json",
        ".venv",
        "evals/diagnostics",
        ".virtual-insanity",
        ".pytest_cache",
    ):
        assert any(token in item for item in excluded)


def test_stage_refuses_dirty_head(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("virtual_insanity.publishing.working_tree_dirty", lambda _repo: True)
    with pytest.raises(ConfigurationError, match="dirty"):
        stage_from_git(tmp_path / "stage", repo=tmp_path)


def test_gitignore_still_blocks_env() -> None:
    text = (Path(__file__).resolve().parents[2] / ".gitignore").read_text(encoding="utf-8")
    assert ".env" in text
    assert "traces/" in text


def test_audit_refuses_runtime_prefixes(tmp_path: Path) -> None:
    leaked = tmp_path / ".pytest_cache" / "v" / "cache"
    leaked.mkdir(parents=True)
    (leaked / "nodeids").write_text("[]", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="private runtime data"):
        audit_staged(tmp_path)
