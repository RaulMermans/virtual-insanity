"""Example 3: Controlled fixture browser extraction via the public SDK."""

from __future__ import annotations

import os
from pathlib import Path

from virtual_insanity import MissionRequest, VirtualInsanity

ROOT = Path(__file__).resolve().parents[1]
BROWSER_FIXTURE = ROOT / "evals" / "fixtures" / "browser" / "site"


def main() -> None:
    engine = VirtualInsanity(
        profile="restricted-preview",
        provider_name=os.environ.get("VI_MODEL_PROVIDER", "ollama"),
        model=os.environ.get("VI_MODEL_ID", "qwen3-coder:30b"),
        protocol="ollama_tools",
    )
    result = engine.run(
        MissionRequest(
            objective=(
                "Open the synthetic fixture portal at http://vi.fixtures.test/metrics.html "
                "and extract the active site code displayed on the page."
            ),
            dry_run=False,
            enable_browser=True,
            fixture_root=str(BROWSER_FIXTURE),
            max_steps=10,
            timeout_seconds=90.0,
        )
    )
    print(f"run_id={result.run_id} status={result.status.value}")
    print(f"modalities={result.executed_modalities}")
    print(f"output={result.output.get('answer')}")


if __name__ == "__main__":
    main()
