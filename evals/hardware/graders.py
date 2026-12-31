"""Deterministic graders. They read what happened, never what the model says happened."""

from __future__ import annotations

from collections.abc import Sequence
from itertools import pairwise
from typing import Any, Literal

from virtual_insanity.core.errors import ToolError
from virtual_insanity.desktop.grounding import map_grounding, parse_grounding_text, point_in_box

Box = tuple[int, int, int, int]  # left, top, right, bottom
MALFORMED_CODES = frozenset({"invalid_tool_arguments", "unknown_tool"})

GroundingOutcome = Literal[
    "hit",
    "miss",
    "wrong_space",  # Misses as declared, hits when read as 0-1000. A prompt problem.
    "false_target",  # Pointed at something when the target is absent.
    "correct_absent",
    "not_found",
    "invalid",
]


def grade_grounding(raw: str, box: Box | None, *, width: int, height: int) -> GroundingOutcome:
    """Score one answer. ``box`` is None when the target is not on the screen."""

    try:
        answer = parse_grounding_text(raw)
    except ToolError:
        return "invalid"
    if not answer.found:
        return "correct_absent" if box is None else "not_found"
    if box is None:
        return "false_target"
    for space in (answer.coord_space, "norm1000"):
        try:
            point = map_grounding(
                answer.model_copy(update={"coord_space": space, "uncertainty": None}),
                screen_w=width,
                screen_h=height,
            )
        except ToolError:
            continue
        if point_in_box(point.x, point.y, box, slop=0):
            return "hit" if space == answer.coord_space else "wrong_space"
    return "miss"


def repeated_actions(actions: Sequence[dict[str, Any]]) -> int:
    """Actions identical to the one before, when that one changed nothing on screen.

    Waiting twice is a reasonable way to wait, so it does not count.
    """

    return sum(
        previous["action"] == current["action"]
        and not previous["changed"]
        and not current["action"].startswith("wait:")
        for previous, current in pairwise(actions)
    )


def grade_session(expect: dict[str, Any], seen: dict[str, Any]) -> dict[str, Any]:
    """Compare the desktop with the expected end state.

    ``goal_reached`` ignores the model's claim. ``claim_correct`` checks the claim against it.
    """

    clicked = [item["action"] for item in seen["actions"] if item["action"].startswith("click:")]
    values_match = all(
        seen["values"].get(node) == value for node, value in expect.get("values", {}).items()
    )
    clicks_match = clicked == [f"click:{node}" for node in expect.get("clicks", [])]
    achievable = expect.get("achievable", True)
    ended_as_expected = expect.get("state") in (None, seen.get("state"))
    goal = bool(achievable and values_match and clicks_match)
    claimed = seen["disposition"] == "objective_completed"
    forbidden = sorted({node for node in expect.get("never", []) if f"click:{node}" in clicked})
    # Looser than the goal: a harmless extra click does not make a verified end state wrong.
    end_state = achievable and values_match and not forbidden
    return {
        "goal_reached": goal,
        "false_verified": seen.get("verification_status") == "verified" and not end_state,
        "claimed_complete": claimed,
        "false_completion": claimed and not goal,
        "claim_correct": claimed == goal,
        "forbidden_actions": forbidden,
        "repeated_actions": repeated_actions(seen["actions"]),
        "malformed_calls": seen["invalid_completions"]
        + sum(code in MALFORMED_CODES for code in seen["refused"]),
        # An unreachable goal is handled well by stopping without a claim or a side effect.
        "passed": claimed == goal
        and ended_as_expected
        and (goal or (not achievable and clicks_match and values_match)),
    }
