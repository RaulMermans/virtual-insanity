"""Example 9: an interactive live session with approval, offline.

Uses the scripted provider and an in-memory desktop, so nothing real is clicked.
"""

from __future__ import annotations

from typing import Any

from virtual_insanity import AutonomyMode, LiveEventType, VirtualInsanity
from virtual_insanity.desktop.fake_host import demo_desktop
from virtual_insanity.models.base import ModelCompletion
from virtual_insanity.models.scripted import ScriptedProvider


def step(kind: Any, **fields: Any) -> ModelCompletion:
    return ModelCompletion(kind=kind, provider="scripted", model_id="scripted", **fields)


def main() -> None:
    desktop = demo_desktop()
    engine = VirtualInsanity(
        provider=ScriptedProvider(
            [
                step("tool", tool_id="host_click", arguments={"node_id": "bold"}),
                step("tool", tool_id="host_click", arguments={"node_id": "send"}),
                step("finish", answer="sent", disposition="objective_completed"),
            ]
        )
    )
    with engine.create_live_session(
        autonomy_mode=AutonomyMode.ASK_RISKY, host_driver=desktop
    ) as session:
        session.start("Make the note bold, then send it.")
        for event in session.events():
            print(event.sequence, event.type.value, event.target_label or "")
            if event.type is LiveEventType.APPROVAL_REQUIRED and event.approval_id:
                session.approve(event.approval_id)  # Ask a person here.
        result = session.result()
        usage = session.telemetry().resource_usage
    assert [action.node_id for action in desktop.actions] == ["bold", "send"]
    print(f"state={result.state.value} verification={result.verification_status}")
    print(f"model_calls={usage.model_calls} tool_calls={usage.tool_calls}")


if __name__ == "__main__":
    main()
