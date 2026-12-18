"""Example 5: Explicitly opted-in bounded desktop interaction (experimental-visual)."""

from __future__ import annotations

import os

from virtual_insanity import MissionRequest, VirtualInsanity


def main() -> None:
    engine = VirtualInsanity(
        profile="experimental-visual",
        provider_name=os.environ.get("VI_MODEL_PROVIDER", "ollama"),
        model=os.environ.get("VI_MODEL_ID", "qwen3-coder:30b"),
        protocol="ollama_tools",
    )
    caps = engine.capabilities()
    print(f"profile={caps.profile.value} experimental={caps.experimental}")
    print(f"visual_available={caps.manifest.visual.available}")

    result = engine.run(
        MissionRequest(
            objective=(
                "Observe the isolated Mousepad editor window and type the exact token "
                "'VI-SDK-VISUAL-07' once into the editor buffer, then finish."
            ),
            dry_run=False,
            enable_visual=True,
            visual_only=True,
            visual_apps=["mousepad"],
            max_steps=10,
            timeout_seconds=120.0,
        )
    )
    print(f"run_id={result.run_id} status={result.status.value}")
    print(f"verification={result.verification_status.value} error={result.error}")


if __name__ == "__main__":
    main()
