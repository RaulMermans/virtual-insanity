from __future__ import annotations

from virtual_insanity.core.progress import detect_no_progress


def test_repeated_failed_desktop_grounding_requests_changed_action() -> None:
    history = [
        {
            "tool_id": "desktop_locate",
            "ok": False,
            "arguments": {"description": "Dismiss button"},
            "error_class": "element_not_found",
        }
        for _ in range(2)
    ]
    assert detect_no_progress(history, artifacts=[], required_artifact=False) == "no_progress"


def test_screenshot_hash_changes_alone_do_not_count_as_progress() -> None:
    history = [
        {
            "tool_id": "desktop_click",
            "ok": True,
            "output": {
                "sha256": str(index),
                "scene": {"observation_id": str(index), "dialog": None},
            },
        }
        for index in range(4)
    ]
    assert detect_no_progress(history, artifacts=[], required_artifact=False) == "no_progress"
