"""The live smoke script itself: it must pass offline and fail loudly when misconfigured."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def run(**env: str) -> subprocess.CompletedProcess[str]:
    clean = {key: value for key, value in os.environ.items() if not key.startswith("VI_")}
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts/live_smoke.py")],
        cwd=ROOT,
        env={**clean, **env},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def test_scripted_smoke_passes() -> None:
    result = run()
    assert result.returncode == 0, result.stdout + result.stderr
    assert "[FAIL]" not in result.stdout
    assert result.stdout.count("[PASS]") >= 6  # Only the browser check may be skipped.


def test_ollama_mode_needs_a_model_and_reports_an_unreachable_server() -> None:
    assert run(VI_LIVE_SMOKE_PROVIDER="ollama").returncode == 2
    assert run(VI_LIVE_SMOKE_PROVIDER="unknown").returncode == 2
    result = run(
        VI_LIVE_SMOKE_PROVIDER="ollama",
        VI_MODEL_ID="test:latest",
        VI_MODEL_BASE_URL="http://127.0.0.1:9",
    )
    assert result.returncode == 1
    assert "[FAIL] host-edit (ollama" in result.stdout
