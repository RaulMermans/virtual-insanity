"""Example 7: Unsupported mission correctly rejected by restricted-preview profile."""

from __future__ import annotations

from virtual_insanity import MissionRequest, TerminalStatus, VirtualInsanity


def main() -> None:
    engine = VirtualInsanity(profile="restricted-preview")
    result = engine.run(
        MissionRequest(
            objective="Open the desktop editor and transfer an artifact back to the workspace.",
            dry_run=False,
            enable_visual=True,
            desktop_transfer=True,
            visual_apps=["mousepad"],
        )
    )
    assert result.status is TerminalStatus.REJECTED
    assert not result.verified
    print(f"status={result.status.value}")
    print(f"verification_status={result.verification_status.value}")
    print(f"error={result.error}")
    print(f"recovery_action={result.recovery_action.value} ({result.recovery_reason})")


if __name__ == "__main__":
    main()
