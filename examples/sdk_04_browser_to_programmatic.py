"""Example 4: Browser-to-programmatic hybrid analysis via the public SDK."""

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
                "Navigate to http://vi.fixtures.test/ir-a/reports.html, download the "
                "FY2024 CSV report into the workspace, and compute the total FY2024 revenue "
                "using programmatic CSV tools."
            ),
            dry_run=False,
            enable_browser=True,
            fixture_root=str(BROWSER_FIXTURE),
            max_steps=14,
            timeout_seconds=120.0,
        )
    )
    telemetry = engine.telemetry(result, include_events=False)
    print(f"run_id={result.run_id} status={result.status.value}")
    print(f"modalities={telemetry.executed_modalities} tools={len(telemetry.tool_calls)}")
    print(f"output={result.output.get('answer')}")


if __name__ == "__main__":
    main()
