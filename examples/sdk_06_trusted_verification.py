"""Example 6: Trusted runtime-owned verification with AnswerAcceptance."""

from __future__ import annotations

import os
from pathlib import Path

from virtual_insanity import AnswerAcceptance, MissionRequest, VirtualInsanity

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
                "Calculate the exact total 2024 revenue in the attached sales CSV "
                "and report only the numeric value."
            ),
            dry_run=False,
            input_paths=[str(CSV_FIXTURE)],
            acceptance=AnswerAcceptance(number=350.0, tolerance=1e-6),
            max_steps=8,
            timeout_seconds=90.0,
        )
    )
    print(f"run_id={result.run_id}")
    print(f"status={result.status.value} verified={result.verified}")
    print(f"verification_status={result.verification_status.value}")
    print(f"completion_authority={result.completion_authority.value}")
    print(f"output={result.output.get('answer')}")


if __name__ == "__main__":
    main()
