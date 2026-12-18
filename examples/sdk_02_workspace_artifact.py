"""Example 2: Workspace artifact creation and authorized retrieval via the public SDK."""

from __future__ import annotations

import os
from pathlib import Path

from virtual_insanity import MissionRequest, VirtualInsanity

ROOT = Path(__file__).resolve().parents[1]
CSV_FIXTURE = ROOT / "evals" / "fixtures" / "fresh" / "sales.csv"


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
                "Analyze the attached sales CSV, compute the total 2024 revenue, and write "
                "a short summary report to 'summary.txt' containing the total."
            ),
            dry_run=False,
            input_paths=[str(CSV_FIXTURE)],
            workspace_write=True,
            max_steps=10,
            timeout_seconds=90.0,
        )
    )
    print(f"run_id={result.run_id} status={result.status.value}")
    print(f"artifact_integrity={result.artifact_integrity} count={len(result.artifacts)}")
    for ref in engine.artifacts(result):
        artifact = engine.read_artifact(result, ref.artifact_id)
        print(
            f"artifact={ref.relative_path} sha256_ok={artifact.verified_sha256} "
            f"bytes={len(artifact.content_bytes)}"
        )
        print(artifact.as_text())


if __name__ == "__main__":
    main()
