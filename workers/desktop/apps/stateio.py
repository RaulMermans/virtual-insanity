"""Write inspectable GUI state for the evaluator. Not exposed as an agent tool."""

from __future__ import annotations

import json
from pathlib import Path

STATE_PATH = Path("/tmp/vi-desktop-state.json")


def write_state(payload: dict[str, object]) -> None:
    STATE_PATH.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
