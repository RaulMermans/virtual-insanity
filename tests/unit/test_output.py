from __future__ import annotations

from virtual_insanity.core.contracts import OutputContract
from virtual_insanity.core.output import apply_output_contract, describe_output_contract


def test_number_extracts_single_value_without_changing_it() -> None:
    contract = OutputContract(kind="number")
    serialized, ok, corrected = apply_output_contract("There are 2 input files.", contract)
    assert serialized == "2"
    assert ok is True
    assert corrected is True


def test_number_does_not_pick_among_multiple_values() -> None:
    serialized, ok, corrected = apply_output_contract("350 and 445", OutputContract(kind="number"))
    assert serialized == "350 and 445"
    assert ok is False
    assert corrected is False


def test_list_serializes_integers() -> None:
    serialized, ok, _corrected = apply_output_contract("[12, 7]", OutputContract(kind="list"))
    assert serialized == "12, 7"
    assert ok is True


def test_object_does_not_invent_missing_fields() -> None:
    contract = OutputContract(kind="object", fields=["total_revenue_2024", "yoy_growth_pct"])
    serialized, ok, _corrected = apply_output_contract(
        '{"year_over_year_growth_percent": 45.83}',
        contract,
    )
    assert "45.83" in serialized
    assert ok is False


def test_describe_lists_artifact_field_names_only() -> None:
    text = describe_output_contract(
        OutputContract(
            kind="text",
            artifact_fields=["total_revenue_2023", "strongest_segment"],
        )
    )
    assert "total_revenue_2023" in text
    assert "350" not in text
    assert "Software" not in text
