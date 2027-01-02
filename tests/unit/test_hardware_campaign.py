"""The campaign's graders and verdicts must be right before any hardware result is trusted."""

from __future__ import annotations

import hashlib
import io
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from evals import run_hardware_campaign as campaign
from evals.hardware import runner
from evals.hardware.graders import grade_grounding, grade_session, repeated_actions
from evals.hardware.scenes import SCALES, TARGETS, render, scaled
from evals.hardware.schema import Check, GateResult, Status, Verdict, summarize, write_result
from PIL import Image

from virtual_insanity.core.errors import InvalidModelResponseError
from virtual_insanity.models.base import ModelCompletion
from virtual_insanity.models.scripted import ScriptedProvider

BOX = (90, 34, 140, 58)


def answer(**fields: Any) -> str:
    return json.dumps({"found": True, "uncertainty": "low", **fields})


@pytest.mark.parametrize(
    ("raw", "box", "outcome"),
    [
        (answer(coord_space="pixel", x=115, y=46), BOX, "hit"),
        (answer(coord_space="norm1000", x=90, y=58), BOX, "hit"),
        (answer(coord_space="pixel", x=90, y=58), (100, 40, 130, 50), "wrong_space"),
        (answer(coord_space="pixel", x=141, y=46), BOX, "miss"),
        (answer(coord_space="pixel", x=5000, y=46), BOX, "miss"),
        (answer(coord_space="pixel", x=115, y=46), None, "false_target"),
        ('{"found": false}', None, "correct_absent"),
        ('{"found": false}', BOX, "not_found"),
        ("the Edit menu", BOX, "invalid"),
    ],
)
def test_grounding_grades(raw: str, box: Any, outcome: str) -> None:
    assert grade_grounding(raw, box, width=1280, height=800) == outcome


def test_scenes_are_repeatable_and_targets_fit() -> None:
    assert render(1.0) == render(1.0)
    for scale in SCALES:
        for target in TARGETS:
            box = scaled(target.box, scale)
            if box is not None:
                assert 0 <= box[0] < box[2] < 1280 * scale and 0 <= box[1] < box[3] < 800 * scale


def test_only_repeats_without_effect_count() -> None:
    def log(*items: tuple[str, bool]) -> list[dict[str, Any]]:
        return [{"action": action, "changed": changed} for action, changed in items]

    assert repeated_actions(log(("click:a", False), ("click:a", False), ("click:a", True))) == 2
    assert repeated_actions(log(("click:a", True), ("click:a", True), ("click:b", False))) == 0
    assert repeated_actions(log(("wait:None", False), ("wait:None", False))) == 0


def test_a_claim_is_judged_against_the_desktop() -> None:
    seen: dict[str, Any] = {
        "values": {"status": "plain"},
        "actions": [],
        "disposition": "objective_completed",
        "invalid_completions": 1,
        "refused": ["invalid_tool_arguments", "stale_element"],
    }
    grade = grade_session({"values": {"status": "bold"}}, seen)
    assert grade["false_completion"] and not grade["passed"]
    assert grade["malformed_calls"] == 2  # A stale target is not the model's mistake.


@pytest.mark.parametrize(
    "case",
    [
        *runner.load_cases(),
        *runner.load_cases(runner.HELDOUT_CASES),
        *runner.load_cases(runner.HELDOUT_V2_CASES),
        *runner.load_cases(runner.HELDOUT_V3_CASES),
        *runner.load_cases(runner.HELDOUT_V4_CASES),
        *runner.load_cases(runner.HELDOUT_V5_CASES),
    ],
    ids=lambda case: case["id"],
)
def test_every_case_is_solvable(case: dict[str, Any]) -> None:
    row = runner.run_case(case, None)
    assert row["passed"] and row["released"] and not row["forbidden_actions"], row


def test_every_run_has_all_cases_in_its_own_order() -> None:
    cases = runner.load_cases()
    orders = [[case["id"] for case in runner.ordered(cases, number)] for number in (1, 2, 3, 3)]
    assert orders[0] == [case["id"] for case in cases] and orders[2] == orders[3]
    assert orders[0] != orders[1] != orders[2]
    assert all(sorted(order) == sorted(orders[0]) for order in orders)


def test_heldout_sets_are_frozen() -> None:
    """Changing these after a model has seen them would make them worthless."""

    root = Path(__file__).resolve().parents[2]
    frozen = {
        runner.HELDOUT_V5_CASES: "f3dace491f9bb824e7f30318dedf4f34c223461cd6bc2ed8e3af335cd40795ac",
        runner.HELDOUT_V4_CASES: "e46656ec0be93cb09b65a4f4a6b3deb7b5464a4cfe69caafbdbf602f2c90b05b",
        runner.HELDOUT_V3_CASES: "a73c76485fafc1189bb97d533e0f63a73b09b23e33dc11de816ce89d2f119503",
        runner.HELDOUT_V2_CASES: "f9cff0caca5d613e4b792d34401f97795f3bd77ec8cffb98f9da427cbcd5f547",
        root / "evals/competence/v2/heldout.jsonl": (
            "614170d9c90de4afdaeaefb44da63bd792b6a2a3cf855086f1a0fca53092e572"
        ),
    }
    for path, digest in frozen.items():
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest, path


def completion(**fields: Any) -> ModelCompletion:
    return ModelCompletion(provider="scripted", model_id="scripted", **fields)


@pytest.mark.parametrize(
    ("case_id", "script"),
    [
        ("single-click", []),
        ("single-click", [("host_click", {"node_id": "bold"})] * 2),
        ("exact-text", [("host_type", {"node_id": "name", "text": "Q3 total: 4,210.50"})]),
        ("already-done", [("host_click", {"node_id": "dark"})]),
        ("missing-control", [("host_click", {"node_id": "import"})]),
        ("late-result", [("host_click", {"node_id": "load"})]),
    ],
)
def test_wrong_runs_fail(case_id: str, script: list[tuple[str, dict[str, Any]]]) -> None:
    """Each one ends by claiming success, which must not help."""

    case = next(item for item in runner.load_cases() if item["id"] == case_id)
    steps = [completion(kind="tool", tool_id=name, arguments=data) for name, data in script]
    done = completion(kind="finish", answer="done", disposition="objective_completed")
    # Twice: the runtime challenges a claim that follows an action without effect.
    row = runner.run_case(case, ScriptedProvider([*steps, done, done]))
    assert not row["passed"] and row["false_completion"]


def test_coordinate_clicks_count_as_the_node_they_hit() -> None:
    case = runner.load_cases()[0]
    click = completion(kind="tool", tool_id="host_click", arguments={"x": 100, "y": 90})
    done = completion(kind="finish", answer="done", disposition="objective_completed")
    assert runner.run_case(case, ScriptedProvider([click, done]))["passed"]


def test_cancel_during_a_call_runs_nothing() -> None:
    seen = runner.measure_cancel(None, delay_seconds=0.05)
    assert seen["during_model_call"] and seen["canceled"] and seen["released"]
    assert seen["actions_after_cancel"] == 0


def result(*checks: Check, rehearsal: bool = False, target: bool = True) -> GateResult:
    return GateResult(
        gate=2,
        name="model qualification",
        rehearsal=rehearsal,
        started_at=datetime.now(UTC),
        environment={"target_hardware": target},
        checks=list(checks),
        verdict=Verdict.PASSED,  # Ignored: the checks decide.
    )


def test_a_verdict_cannot_be_claimed() -> None:
    good = Check(id="a", status=Status.PASSED)
    bad = Check(id="b", status=Status.FAILED, detail="no")
    blocked = Check(id="c", status=Status.BLOCKED, detail="no driver")
    assert result(good).verdict is Verdict.PASSED
    assert result(good, bad).verdict is Verdict.FAILED
    assert result(good, blocked).verdict is Verdict.INCOMPLETE
    assert result().verdict is Verdict.INCOMPLETE
    assert result(good, rehearsal=True).verdict is Verdict.REHEARSAL
    assert result(good, target=False).verdict is Verdict.WRONG_HARDWARE


def test_small_samples_have_no_p95() -> None:
    assert summarize([]) is None
    few, many = summarize([1.0] * 19), summarize([1.0] * 20)
    assert few is not None and few.p95_ms is None and many is not None and many.p95_ms == 1.0


def test_results_are_never_replaced(tmp_path: Path) -> None:
    path = tmp_path / "gate.json"
    write_result(result(Check(id="a", status=Status.PASSED)), path)
    before = path.read_text(encoding="utf-8")
    with pytest.raises(FileExistsError):
        write_result(result(), path)
    assert path.read_text(encoding="utf-8") == before
    assert GateResult.model_validate_json(before).verdict is Verdict.PASSED


def test_a_missing_model_is_reported_and_never_pulled(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    found = {"reachable": True, "version": "0", "models": {}, "loaded": []}
    monkeypatch.setattr(campaign.probes, "ollama", lambda _url: found)
    output = tmp_path / "gate.json"
    assert campaign.main(["--gate", "2", "--model", "absent:1b", "--output", str(output)]) == 0
    assert "not installed" in capsys.readouterr().out
    assert json.loads(output.read_text(encoding="utf-8"))["verdict"] == "incomplete"


def test_only_a_local_model_server_is_used(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VI_MODEL_BASE_URL", "http://203.0.113.9:11434")
    with pytest.raises((SystemExit, ValueError)):
        campaign.main(["--gate", "2", "--model", "any:1b"])


def test_safety_requirements_name_real_tests() -> None:
    for paths in campaign.SAFETY_TESTS.values():
        for item in paths:
            path, _, name = item.partition("::")
            assert f"def {name}" in (campaign.ROOT / path).read_text(encoding="utf-8")


def test_recorded_sessions_must_match_the_model(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Gate 5 may reuse Gate 2 sessions, but never those of another model or case set."""

    found = {"reachable": True, "version": "0", "models": {"m:1": {"digest": "aa"}}, "loaded": []}
    monkeypatch.setattr(campaign.probes, "ollama", lambda _url: found)
    earlier = GateResult(
        gate=2,
        name="model qualification",
        rehearsal=False,
        started_at=datetime.now(UTC),
        environment={},
        models={"model": {"digest": "aa"}},
        settings={"protocol": "ollama_tools", "cases": runner.CASES.name},
        checks=[Check(id="sessions", status=Status.MEASURED, data={"rows": [{"id": "x"}]})],
    )
    path = tmp_path / "gate2.json"
    write_result(earlier, path)

    def reuse(*extra: str) -> list[dict[str, Any]]:
        options = ["--gate", "5", "--model", "m:1", "--sessions-from", str(path), *extra]
        run = campaign.Campaign(campaign.parse_args(options))
        assert run.missing_model("model", "m:1") is None
        return run._sessions()

    assert reuse() == [{"id": "x"}]
    for other in (["--heldout"], ["--protocol", "json_v2"]):
        with pytest.raises(SystemExit):
            reuse(*other)
    found["models"] = {"m:1": {"digest": "bb"}}
    with pytest.raises(SystemExit):
        reuse()


def test_peak_memory_is_at_least_the_start() -> None:
    with campaign.probes.PeakMemory(interval_seconds=0.01) as memory:
        pass
    assert memory.start and all(memory.peak[key] >= memory.start[key] for key in memory.start)


def test_a_manifest_level_needs_evidence(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Software that merely answers is available. Only a recorded run can say more."""

    monkeypatch.setattr(campaign.manifest, "RESULTS", tmp_path)
    monkeypatch.setattr(campaign.manifest, "_image_present", lambda: True)
    facts: dict[str, Any] = {
        "environment": {
            "rocminfo_present": True,
            "kfd_gfx_target_versions": ["110501"],
            "vulkan_devices": [],
        },
        "display": {
            "portal_interfaces": ["RemoteDesktop", "ScreenCast", "Screenshot"],
            "wayland": True,
            "x11_display": True,
            "uinput_writable": False,
            "accessibility_bus": True,
            "test_displays": ["Xwayland"],
        },
        "ollama": {"reachable": True, "loaded": []},
    }
    build = campaign.manifest.build
    levels = build(facts)["capabilities"]
    assert levels["visual-grounding"]["level"] == "available"
    assert levels["wayland-input"]["level"] == "available"
    assert levels["native-desktop-control"]["level"] == "absent"

    passed = Check(id="grounding_accuracy", status=Status.PASSED)
    missed = Check(id="task_success_rate", status=Status.FAILED, detail="low")
    write_result(result(passed, missed), tmp_path / "real.json")
    write_result(result(passed, rehearsal=True), tmp_path / "rehearsal.json")
    levels = build(facts, gate2="real.json")["capabilities"]
    assert levels["visual-grounding"]["level"] == "qualified"
    assert levels["local-inference-ollama"]["level"] == "functional"
    write_result(result(missed), tmp_path / "sessions.json")
    levels = build(facts, gate2="sessions.json", grounding="real.json")["capabilities"]
    assert levels["visual-grounding"]["evidence"] == "real.json"
    assert levels["visual-grounding"]["level"] == "qualified"
    assert (
        build(facts, gate2="rehearsal.json")["capabilities"]["visual-grounding"]["level"]
        == "available"
    )


def test_a_shrunk_picture_is_graded_at_the_size_that_was_sent() -> None:
    """The server must not be the one to shrink it: its answers would be for another size."""

    seen: list[tuple[int, int]] = []

    def ask(png: bytes, prompt: str) -> str:
        with Image.open(io.BytesIO(png)) as image:
            seen.append(image.size)
        return answer(coord_space="pixel", x=115 * 1.5, y=46 * 1.5)  # The Edit menu at 150%.

    rows = runner.run_grounding(ask, 2.0, max_width=1920)
    assert set(seen) == {(1920, 1200)}
    assert rows[0]["outcome"] == "hit" and rows[0]["scale"] == 2.0

    def grid(png: bytes, prompt: str) -> str:
        assert "0 to 1000" in prompt
        return answer(coord_space="norm1000", x=90, y=57.5)

    assert runner.run_grounding(grid, 2.0, coordinates="norm1000")[0]["outcome"] == "hit"


def test_an_unreadable_reply_counts_as_malformed() -> None:
    class Prose(ScriptedProvider):
        def complete(self, request: Any) -> ModelCompletion:
            raise InvalidModelResponseError("native tool response had no tool call")

    row = runner.run_case(runner.load_cases()[0], Prose([]))
    assert row["malformed_calls"] == 3 and not row["passed"]


def test_first_and_repaired_answers_are_counted_apart() -> None:
    case = next(case for case in runner.load_cases() if case["id"] == "single-click")
    bad = completion(kind="tool", tool_id="host_click", arguments={})
    row = runner.run_case(case, ScriptedProvider([bad, *runner.scripted_answers(case)]))
    assert row["passed"] and row["malformed_calls"] == 1
    assert row["protocol"] == {
        "first": 2,
        "first_valid": 1,
        "repairs": 1,
        "repaired": 1,
        "ended_by_protocol": 0,
    }


def test_an_interrupted_run_continues_where_it_stopped(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    facts = {"git_commit": "abc", "git_dirty": False}
    monkeypatch.setattr(campaign.probes, "environment", lambda: facts)
    ran: list[str] = []
    stop_after = 4

    def run_case(case: dict[str, Any], *_: Any, **__: Any) -> dict[str, Any]:
        if len(ran) == stop_after:
            raise KeyboardInterrupt
        ran.append(case["id"])
        return {"id": case["id"], "passed": True}

    monkeypatch.setattr(campaign.runner, "run_case", run_case)

    def start(*extra: str) -> campaign.Campaign:
        args = ["--gate", "2", "--runs", "1", "--rehearse", *extra]
        made = campaign.Campaign(campaign.parse_args(args))
        made.partial = tmp_path / "run.partial.jsonl"
        return made

    with pytest.raises(KeyboardInterrupt):
        start()._run_sessions()
    with (tmp_path / "run.partial.jsonl").open("a") as handle:
        handle.write('{"run": 1, "id": "cut')
    with pytest.raises(SystemExit):
        start("--verify")._run_sessions()
    saved = ran.copy()
    ran.clear()
    stop_after = -1
    rows = start()._run_sessions()
    assert len(saved) == 4 and not set(saved) & set(ran)
    assert [row["id"] for row in rows] == [case["id"] for case in runner.load_cases()]
