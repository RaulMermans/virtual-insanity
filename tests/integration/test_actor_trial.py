"""The trial's tasks can be done, and its grader notices work that was only claimed."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from evals.hardware import actor_trial as trial

from virtual_insanity.desktop.isolated_host import IsolatedHostDriver


def image_built() -> bool:
    try:
        return IsolatedHostDriver.image_id() is not None
    except FileNotFoundError:
        return False


pytestmark = pytest.mark.skipif(
    not image_built(), reason="the host-driver image is not built on this machine"
)


def test_scripts_can_do_every_task() -> None:
    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(lambda name: trial.run_task(name, None, None), trial.TASKS))
    assert [row["id"] for row in rows if not row["passed"]] == []
    assert not any(row["false_verified"] for row in rows)


def test_a_note_that_was_typed_but_not_saved_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    lazy = {**trial.TASKS["save-note"], "script": trial.TASKS["save-note"]["script"][:1]}
    monkeypatch.setitem(trial.TASKS, "save-note", lazy)
    row = trial.run_task("save-note", None, None)
    assert row["proposed"] == "objective_completed" and row["file"] == ""
    assert not row["passed"] and row["verification_status"] == "failed"
