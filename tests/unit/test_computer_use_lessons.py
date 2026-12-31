"""Every recorded lesson must say where it came from and how far it was checked."""

import json
from pathlib import Path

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


def test_the_runtime_never_loads_lessons() -> None:
    for source in (ROOT / "src").rglob("*.py"):
        assert "lessons.json" not in source.read_text(encoding="utf-8"), source
