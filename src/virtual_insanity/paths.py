"""Filesystem locations that must not import config or the graph."""

from __future__ import annotations

from pathlib import Path


def default_policy_path() -> Path:
    return Path(__file__).resolve().parents[2] / "policies" / "default.yaml"
