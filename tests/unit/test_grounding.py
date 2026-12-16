from __future__ import annotations

import pytest

from virtual_insanity.core.errors import ToolError
from virtual_insanity.desktop.grounding import GroundingBox, map_grounding, parse_grounding_text


def test_norm1_maps_to_pixels() -> None:
    mapped = map_grounding(
        GroundingBox(found=True, coord_space="norm1", x=0.5, y=0.25, uncertainty="low"),
        screen_w=1024,
        screen_h=768,
    )
    assert mapped.x == 512
    assert mapped.y == 192
    assert mapped.coord_space == "norm1"


def test_norm1000_is_not_treated_as_pixels() -> None:
    mapped = map_grounding(
        GroundingBox(found=True, coord_space="norm1000", x=500, y=250, uncertainty="low"),
        screen_w=1024,
        screen_h=768,
    )
    assert mapped.x == 512
    assert mapped.y == 192


def test_inferred_norm1_when_values_are_unit_interval() -> None:
    mapped = map_grounding(
        GroundingBox(found=True, x=0.1, y=0.2, uncertainty="low"),
        screen_w=1000,
        screen_h=800,
    )
    assert mapped.coord_space == "norm1"
    assert mapped.x == 100
    assert mapped.y == 160


def test_high_uncertainty_is_a_failure() -> None:
    with pytest.raises(ToolError, match="uncertain"):
        map_grounding(GroundingBox(found=True, x=10, y=10, uncertainty="high"))


def test_missing_element_fails() -> None:
    with pytest.raises(ToolError, match="not located"):
        map_grounding(parse_grounding_text('{"found":false,"uncertainty":"high"}'))


def test_out_of_bounds_pixels_rejected() -> None:
    with pytest.raises(ToolError, match="out of bounds"):
        map_grounding(
            GroundingBox(found=True, coord_space="pixel", x=2000, y=10, uncertainty="low"),
            screen_w=1024,
            screen_h=768,
        )


def test_non_finite_or_incomplete_grounding_rejected() -> None:
    with pytest.raises(ToolError, match="schema validation"):
        parse_grounding_text('{"found":true,"coord_space":"pixel","x":NaN,"y":1}')
    with pytest.raises(ToolError, match="incomplete"):
        map_grounding(GroundingBox(found=True, coord_space="pixel", x=1, y=1, x2=2))
