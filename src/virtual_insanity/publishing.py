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
    ".pytest_cache",
    "evals/diagnostics",
    "data",
)

FORBIDDEN_STAGED_PREFIXES = (
    ".virtual-insanity/",
    ".pytest_cache/",
    "evals/diagnostics/",
    "traces/",
    "workspaces/",
    "checkpoints/",
    "gaia/files/",
    "gaia/runs/",
)

_SECRET_SNIPPETS = (
    "HF_TOKEN=",
    "HUGGING_FACE_HUB_TOKEN=",
    "VI_SEARCH_API_KEY=",
    "BRAVE_API_KEY=",
    "BEGIN OPENSSH PRIVATE KEY",
)


def release_excludes() -> tuple[str, ...]:
    return (
        *EXCLUDE_PATHS,
        "gaia/manifest.json",
        "submission-preview.json",
        "evals/results/private",
    )


def audit_staged(dest: Path) -> None:
    for path in dest.rglob("*"):
        if not path.is_file():
            continue
        relative = str(path.relative_to(dest)).replace("\\", "/")
        lowered = relative.lower()
        forbidden = any(
            lowered == prefix[:-1] or lowered.startswith(prefix)
            for prefix in FORBIDDEN_STAGED_PREFIXES
        )
        if forbidden:
            raise ConfigurationError(f"staged tree contains private runtime data: {relative}")
        if path.name == "publishing.py":
            continue
        if "gaia/files" in lowered or "gaia/runs" in lowered:
            raise ConfigurationError(f"staged tree contains private GAIA data: {relative}")
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for marker in _SECRET_SNIPPETS:
            if marker.endswith("="):
                assigned = any(
                    line.startswith(marker) and line[len(marker) :].strip()
                    for line in text.splitlines()
                )
                if assigned:
                    raise ConfigurationError(
                        f"staged tree contains credential marker in {relative}"
                    )
            elif marker in text:
                raise ConfigurationError(f"staged tree contains credential marker in {relative}")


def working_tree_dirty(repo: Path) -> bool:
    proc = subprocess.run(
        ["git", "-C", str(repo), "status", "--porcelain"],
        check=False,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return True
    return bool(proc.stdout.strip())


def stage_from_git(dest: Path, *, repo: Path) -> Path:
    if working_tree_dirty(repo):
        raise ConfigurationError(
            "working tree is dirty; git HEAD is not the assessed implementation"
        )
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
    audit_staged(dest)
    return dest


def stage_space_package(dest: Path, *, repo: Path) -> Path:
    """Space layout: README.md and app.py at package root. Does not upload."""

    staged = stage_from_git(dest, repo=repo)
    space_readme = staged / "spaces" / "README.md"
    space_app = staged / "spaces" / "app.py"
    space_requirements = staged / "spaces" / "requirements.txt"
    if not space_readme.is_file() or not space_app.is_file() or not space_requirements.is_file():
        raise ConfigurationError("Space shell missing from git archive")
    (staged / "README.md").write_bytes(space_readme.read_bytes())
    (staged / "app.py").write_bytes(space_app.read_bytes())
    (staged / "requirements.txt").write_bytes(space_requirements.read_bytes())
    return staged
