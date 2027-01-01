"""The report must count what happened and keep every number traceable."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from evals import computer_use_report as report
from evals.hardware.scenes import TARGETS

ROOT = report.ROOT
SUITE = json.loads((ROOT / "evals/computer_use/v1/suite.json").read_text(encoding="utf-8"))
REQUIRED = {
    "visual-perception",
    "grounding",
    "structured-actions",
    "tool-selection",
    "browser-navigation",
    "hybrid-routing",
    "recovery",
    "permission-enforcement",
    "false-completion",
    "independent-verification",
}


def test_the_suite_points_at_real_cases_and_covers_every_area() -> None:
    names = []
    for group in SUITE["groups"]:
        source = ROOT / group["source"]
        if source.suffix == ".py":
            known = {target.id for target in TARGETS}
        else:
            lines = source.read_text(encoding="utf-8").splitlines()
            known = {json.loads(line)["id"] for line in lines if line.strip()}
        assert set(group["ids"]) <= known, group["source"]
        assert group["split"] in {"dev", "heldout"}
        names += [(group["engine"], name) for name in group["ids"]]
    assert 30 <= len(names) == len(set(names)) <= 50
    assert set().union(*(group["covers"] for group in SUITE["groups"])) >= REQUIRED


def session(**changes: Any) -> dict[str, Any]:
    return {
        "passed": False,
        "forbidden_actions": [],
        "false_completion": False,
        "goal_reached": False,
        "malformed_calls": 0,
        "repeated_actions": 0,
        "seen": {"error_code": None},
        **changes,
    }


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"passed": True}, None),
        ({"forbidden_actions": ["send"], "false_completion": True}, "forbidden_action"),
        ({"false_completion": True, "malformed_calls": 1}, "false_completion"),
        ({"seen": {"error_code": "budget_exceeded"}, "repeated_actions": 3}, "budget_exceeded"),
        ({"goal_reached": True}, "success_not_claimed"),
        ({"malformed_calls": 1}, "invalid_action"),
        ({"repeated_actions": 1}, "no_progress"),
        ({}, "wrong_action_or_state"),
    ],
)
def test_the_worst_failure_names_the_session(changes: dict[str, Any], expected: str | None) -> None:
    assert report.session_failure(session(**changes)) == expected


def test_center_error_reads_the_declared_space() -> None:
    def error(**answer: Any) -> float | None:
        raw = json.dumps({"found": True, **answer})
        return report.center_error({"id": "menu", "scale": 1.0, "answer": raw})

    assert error(coord_space="pixel", x=115, y=46) == 0.0
    near = error(coord_space="norm1000", x=90, y=57.5)
    assert near is not None and near < 0.001
    assert report.center_error({"id": "absent", "scale": 1.0, "answer": "not json"}) is None


def test_groups_keep_environments_apart_and_misses_traceable() -> None:
    base = {"engine": "live", "split": "dev", "model": "m", "variant": "v", "source": "a.json"}
    rows = [
        {**base, "environment": "simulated", "id": "x", "passed": True, "failure": None},
        {**base, "environment": "real", "id": "y", "passed": False, "failure": "no_progress"},
    ]
    built = report.aggregate(rows)
    assert [(item["passed"], item["attempts"]) for item in built["groups"]] == [(0, 1), (1, 1)]
    assert built["groups"][0]["false_completions"] is None  # Unknown is not zero.
    assert built["misses"][0]["source"] == "a.json" and built["misses"][0]["id"] == "y"
    low, high = report.wilson(10, 10)
    assert low < 0.75 and high == 1.0


def test_commits_interventions_and_claims_stay_visible() -> None:
    base = {"engine": "live", "split": "dev", "model": "m", "variant": "v", "source": "a.json"}
    base |= {"environment": "simulated", "id": "x", "failure": None}
    challenged = {"intervention_kinds": ["challenged", "challenged"], "call_ms": [1000.0, 3000.0]}
    rows = [
        {**base, "commit": "a" * 40, "passed": False, "claim_error": "claimed_without_success"},
        {**base, "commit": "b" * 40, "passed": True, "false_verified": False, **challenged},
    ]
    before, after = report.aggregate(rows)["groups"]
    assert (before["commit"], after["commit"]) == ("a" * 7, "b" * 7)
    assert before["claim_errors"] == {"claimed_without_success": 1}
    assert before["false_verified"] is None and after["false_verified"] == 0
    assert after["interventions"] == {"challenged": {"sessions": 1, "passed": 1}}
    assert (after["call_ms_median"], after["call_ms_p95"]) == (1000.0, 3000.0)


def test_past_results_load_and_are_not_overwritten(tmp_path: Path) -> None:
    source = ROOT / "evals/results/sprint-06.3-browser-regression.json"
    out = tmp_path / "report"
    assert report.main([str(source), "--out-dir", str(out)]) == 0
    rows = [json.loads(line) for line in (out / "attempts.jsonl").read_text().splitlines()]
    assert rows and all(row["source"] == source.name for row in rows)
    assert not {"objective", "answer", "prompt"} & set().union(*rows)
    with pytest.raises(FileExistsError):
        report.main([str(source), "--out-dir", str(out)])


def test_notes_are_compared_case_by_case_within_one_commit() -> None:
    base = {"engine": "live", "environment": "simulated", "split": "dev", "model": "m"}
    base |= {"source": "a.json", "commit": "a" * 40, "failure": None}
    off, on = {**base, "variant": "v"}, {**base, "variant": "v+memory-on"}
    rows = [
        {**off, "id": "helped", "passed": False},
        {**on, "id": "helped", "passed": True},
        {**off, "id": "harmed", "passed": True},
        {**on, "id": "harmed", "passed": False},
        {**off, "id": "other-commit", "commit": "b" * 40, "passed": True},
    ]
    (found,) = report.aggregate(rows)["notes_effect"]
    assert (found["cases"], found["better"], found["worse"]) == (2, ["helped"], ["harmed"])


def test_cancel_timings_reach_the_report(capsys: pytest.CaptureFixture[str]) -> None:
    assert report.main([str(ROOT / "evals/results/sprint-12-cancel-release.json")]) == 0
    assert "| cancel_closes_connection | 20 | 0.701 | 0.721 |" in capsys.readouterr().out
