"""Reviewed public-code staging. Exclusions are not the only privacy control."""

from __future__ import annotations

import subprocess
from pathlib import Path

from virtual_insanity.core.errors import ConfigurationError

EXCLUDE_PATHS = (
    ".env",
    ".env.local",
    ".venv",
    "traces",
    "checkpoints",
    "artifacts",
    "workspaces",
    ".virtual-insanity",
    "evals/diagnostics",
    "data",
)


def release_excludes() -> tuple[str, ...]:
    return (*EXCLUDE_PATHS, "gaia/manifest.json", "submission-preview.json")


def stage_from_git(dest: Path, *, repo: Path) -> Path:
    if dest.exists() and any(dest.iterdir()):
        raise ConfigurationError("staging directory is not empty")
    dest.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["git", "-C", str(repo), "archive", "--format=tar", "HEAD"],
        check=False,
        capture_output=True,
    )
    if proc.returncode != 0:
        raise ConfigurationError("git archive failed; publish only from an approved commit")
    extract = subprocess.run(
        ["tar", "-xf", "-", "-C", str(dest)],
        input=proc.stdout,
        check=False,
        capture_output=True,
    )
    if extract.returncode != 0:
        raise ConfigurationError("failed to extract git archive")
    for relative in release_excludes():
        target = dest / relative
        if target.exists():
            raise ConfigurationError(f"staged tree still contains {relative}")
    return dest


def stage_space_package(dest: Path, *, repo: Path) -> Path:
    """Space layout: README.md and app.py at package root. Does not upload."""

    staged = stage_from_git(dest, repo=repo)
    space_readme = staged / "spaces" / "README.md"
    space_app = staged / "spaces" / "app.py"
    if not space_readme.is_file() or not space_app.is_file():
        raise ConfigurationError("Space shell missing from git archive")
    (staged / "README.md").write_bytes(space_readme.read_bytes())
    (staged / "app.py").write_bytes(space_app.read_bytes())
    return staged
