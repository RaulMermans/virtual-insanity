from __future__ import annotations

from virtual_insanity.observability.events import EventType, TraceEvent


def test_secret_like_values_in_permitted_fields_are_redacted() -> None:
    event = TraceEvent(
        run_id="abcdefgh",
        event_type=EventType.MISSION_STARTED,
        status="started-sk-secret-example",
        error_class="tool_error",
    )
    dumped = event.sanitized_dump()
    assert dumped["status"] == "redacted"
    assert "sk-secret-example" not in str(dumped)
    assert "objective" not in dumped
    assert "arguments" not in dumped
