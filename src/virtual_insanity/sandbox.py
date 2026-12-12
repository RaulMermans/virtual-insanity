"""Sandbox readiness probe. python_execute stays unavailable without isolation."""

from __future__ import annotations

import shutil
import subprocess
from typing import Any


def inspect_sandbox() -> dict[str, Any]:
    docker = shutil.which("docker")
    if docker is None:
        return {
            "python_execute": "blocked",
            "runtime": None,
            "available": False,
            "isolated": False,
            "reason": "no local container runtime found; python_execute is not implemented",
        }
    try:
        completed = subprocess.run(
            [docker, "info", "--format", "{{.ID}}"],
            check=False,
            capture_output=True,
            text=True,
            timeout=3,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {
            "python_execute": "blocked",
            "runtime": "docker",
            "available": False,
            "isolated": False,
            "reason": "docker binary present but daemon inspection failed",
        }
    if completed.returncode != 0:
        return {
            "python_execute": "blocked",
            "runtime": "docker",
            "available": False,
            "isolated": False,
            "reason": "docker daemon is not usable; python_execute remains blocked",
        }
    return {
        "python_execute": "blocked",
        "runtime": "docker",
        "available": True,
        "isolated": False,
        "reason": (
            "docker is present but python_execute is blocked until an approved "
            "non-root, no-network worker image and isolation tests exist"
        ),
    }
