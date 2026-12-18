from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_wheel_exposes_default_policy_and_public_sdk(tmp_path: Path) -> None:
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
    data_dir = tmp_path / "sdk_data"
    completed = subprocess.run(
        [
            str(python),
            "-c",
            (
                "import sys; "
                "from pathlib import Path; "
                "import virtual_insanity as vi; "
                "from virtual_insanity import VirtualInsanity, MissionRequest, TerminalStatus; "
                "from virtual_insanity.paths import default_policy_path; "
                "assert vi.__version__ == '0.6.0a1', vi.__version__; "
                "assert 'playwright' not in sys.modules; "
                "p = default_policy_path(); assert p.is_file(), p; "
                f"engine = VirtualInsanity(profile='restricted-preview', "
                f"data_dir=Path({str(data_dir)!r})); "
                "caps = engine.capabilities(); "
                "assert caps.profile.value == 'restricted-preview'; "
                "dry = engine.run(MissionRequest(objective='wheel dry run', dry_run=True)); "
                "assert dry.status is TerminalStatus.DRY_RUN_COMPLETED; "
                "rej = engine.run(MissionRequest("
                "objective='blocked visual', dry_run=False, enable_visual=True)); "
                "assert rej.status is TerminalStatus.REJECTED; "
                "print('WHEEL_SDK_OK')"
            ),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "WHEEL_SDK_OK" in completed.stdout
