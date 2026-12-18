"""Example 8: Consuming a failed/blocked mission cleanly in an external application."""

from __future__ import annotations

from virtual_insanity import (
    MissionRequest,
    RecoveryAction,
    TerminalStatus,
    VirtualInsanity,
)


def handle_mission_result(engine: VirtualInsanity, request: MissionRequest) -> str:
    result = engine.run(request)
    telemetry = engine.telemetry(result, include_events=False)

    if result.verified and result.status is TerminalStatus.SUCCEEDED:
        return f"ACCEPT: {result.output.get('answer')}"
    if result.status is TerminalStatus.REJECTED:
        return (
            f"REJECTED ({result.error.code if result.error else 'unknown'}): "
            f"action={result.recovery_action.value}"
        )
    if result.recovery_action is RecoveryAction.FIX_INPUT_OR_CONTRACT:
        return (
            f"FIX_CONFIG ({result.error.code if result.error else 'unknown'}): "
            f"{result.recovery_reason} [trace={telemetry.trace_ref}]"
        )
    return (
        f"ESCALATE (status={result.status.value}, "
        f"verification={result.verification_status.value}, "
        f"failures={telemetry.failure_categories})"
    )


def main() -> None:
    # Live run with no provider configured produces a structured BLOCKED outcome.
    engine = VirtualInsanity(profile="restricted-preview")
    decision = handle_mission_result(
        engine,
        MissionRequest(
            objective="Compute the sum of 2 and 2.",
            dry_run=False,
        ),
    )
    print(decision)


if __name__ == "__main__":
    main()
