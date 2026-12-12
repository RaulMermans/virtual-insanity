from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_wheel_exposes_default_policy(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    venv = tmp_path / "venv"
    built = subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(dist)],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert built.returncode == 0, built.stdout + built.stderr
    wheels = list(dist.glob("virtual_insanity-*.whl"))
    assert wheels
    subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
    pip = venv / "bin" / "pip"
    python = venv / "bin" / "python"
    subprocess.run([str(pip), "install", str(wheels[0])], check=True, capture_output=True)
    completed = subprocess.run(
        [
            str(python),
            "-c",
            "from virtual_insanity.paths import default_policy_path; p=default_policy_path(); "
            "assert p.is_file(), p; print(p.read_text()[:20])",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "version" in completed.stdout
