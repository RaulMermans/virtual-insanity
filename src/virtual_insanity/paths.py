"""Filesystem locations that must not import config or the graph."""

from __future__ import annotations

from pathlib import Path


def default_policy_path() -> Path:
    packaged = Path(__file__).resolve().parent / "resources" / "default.yaml"
    if packaged.is_file():
        return packaged
    repo = Path(__file__).resolve().parents[2] / "policies" / "default.yaml"
    if repo.is_file():
        return repo
    raise FileNotFoundError("default execution policy is not installed")
