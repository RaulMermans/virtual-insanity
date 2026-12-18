"""Example 1: Programmatic CSV analysis using the public restricted-preview SDK."""

from __future__ import annotations

import os
from pathlib import Path

from virtual_insanity import MissionRequest, VirtualInsanity

ROOT = Path(__file__).resolve().parents[1]
CSV_FIXTURE = ROOT / "evals" / "fixtures" / "heldout" / "sales.csv"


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
                "Inspect the attached sales CSV and calculate the total 2024 revenue "
                "across all segments. Return the numeric total."
            ),
            dry_run=False,
            input_paths=[str(CSV_FIXTURE)],
            max_steps=8,
            timeout_seconds=90.0,
        )
    )
    print(f"run_id={result.run_id}")
    print(f"status={result.status.value} verification={result.verification_status.value}")
    print(f"modalities={result.executed_modalities} trace={result.trace_ref}")
    print(f"output={result.output.get('answer')}")


if __name__ == "__main__":
    main()
