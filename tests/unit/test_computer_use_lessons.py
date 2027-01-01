"""Every recorded lesson must say where it came from and how far it was checked."""

import json
from pathlib import Path

import pytest
from evals.hardware import lessons

ROOT = Path(__file__).resolve().parents[2]
RECORD = json.loads((ROOT / "evals/computer_use/v1/lessons.json").read_text(encoding="utf-8"))


def test_lessons_have_provenance_scope_and_status() -> None:
    assert RECORD["version"] >= 1
    ids = [lesson["id"] for lesson in RECORD["lessons"]]
    assert len(ids) == len(set(ids))
    for lesson in RECORD["lessons"]:
        assert lesson["status"] in RECORD["statuses"], lesson["id"]
        assert lesson["applies_to"]["models"], lesson["id"]
        assert lesson["evidence"], lesson["id"]
        for name in lesson["evidence"]:
            assert (ROOT / "evals/results" / name).is_file(), name
        if lesson["status"] == "fix_measured":
            assert len(lesson["evidence"]) >= 2, lesson["id"]


def test_v2_adds_scope_version_and_withdrawal() -> None:
    record = json.loads(lessons.LESSONS.read_text(encoding="utf-8"))
    known = {lesson["id"] for lesson in record["lessons"]}
    assert {lesson["id"] for lesson in RECORD["lessons"]} <= known
    for lesson in record["lessons"]:
        assert lesson["status"] in record["statuses"] and lesson["kind"] in record["kinds"]
        assert lesson["category"] and lesson["provenance"] and lesson["runtime_versions"]
        assert lesson["superseded_by"] is None or lesson["superseded_by"] in known
        for name in lesson["evidence"]:
            assert (ROOT / "evals/results" / name).is_file(), name


def test_only_lessons_in_scope_are_shown(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    good = {
        "id": "good",
        "kind": "guidance",
        "status": "observed",
        "superseded_by": None,
        "guidance": "g",
        "applies_to": {"models": ["m"], "engine": "simulated desktop"},
        "runtime_versions": ["1"],
    }
    others = [
        {**good, "kind": "runtime"},
        {**good, "status": "rejected"},
        {**good, "superseded_by": "good"},
        {**good, "runtime_versions": ["0"]},
        {**good, "applies_to": {"models": ["other"], "engine": "simulated desktop"}},
    ]
    path = tmp_path / "lessons.json"
    path.write_text(json.dumps({"lessons": [good, *others]}))
    monkeypatch.setattr(lessons, "LESSONS", path)
    assert lessons.select("m", version="1") == [good]


def test_the_runtime_never_loads_lessons() -> None:
    for source in (ROOT / "src").rglob("*.py"):
        assert "lessons.json" not in source.read_text(encoding="utf-8"), source
