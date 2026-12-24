"""``vi-agent live``: safe defaults, approvals, and machine-readable output."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from virtual_insanity.cli import _printable, app

runner = CliRunner()
ANSWERS = {"accept", "decline", "cancel", "what"}


@pytest.fixture
def script(tmp_path: Path) -> Path:
    path = tmp_path / "script.jsonl"
    lines: list[dict[str, Any]] = [
        {"kind": "tool", "tool_id": "host_click", "arguments": {"node_id": "bold"}},
        {"kind": "tool", "tool_id": "host_click", "arguments": {"node_id": "send"}},
        {"kind": "finish", "answer": "ok", "disposition": "objective_completed"},
    ]
    path.write_text("\n".join(json.dumps(line) for line in lines), encoding="utf-8")
    return path


def live(script: Path, *options: str, answers: str | None = None) -> Any:
    base = ["live", "send it", "--provider", "scripted", "--script", str(script), "--fake-desktop"]
    return runner.invoke(app, [*base, "--json-events", *options], input=answers)


def events(result: Any) -> list[dict[str, Any]]:
    # The test runner itself echoes typed answers to stdout, each on its own line.
    lines = result.stdout.splitlines()
    return [json.loads(line) for line in lines if line.strip() not in ANSWERS]


def ran(result: Any) -> list[str]:
    """Labels of the actions that actually ran."""

    label, done = "", []
    for event in events(result):
        label = event.get("target_label", label)
        if event["type"] == "step_completed" and event["ok"]:
            done.append(label)
    return done


def test_dry_run_is_the_default(script: Path) -> None:
    result = live(script)
    assert result.exit_code == 0, result.output
    assert ran(result) == []
    outcomes = [e["outcome"] for e in events(result) if e["type"] == "action_proposed"]
    assert outcomes == ["simulate", "simulate"]


def test_without_an_operator_risky_actions_are_declined(script: Path) -> None:
    result = live(script, "--mode", "ask_risky")
    assert result.exit_code == 0 and ran(result) == ["Bold"]
    final = events(result)[-1]
    assert (final["type"], final["state"], final["auto_declined"]) == ("result", "completed", 1)


@pytest.mark.parametrize(
    ("answers", "expected", "state"),
    [
        ("accept\n", ["Bold", "Send"], "completed"),
        ("what\ndecline\n", ["Bold"], "completed"),
        ("cancel\n", ["Bold"], "canceled"),
        ("", ["Bold"], "canceled"),
    ],
)
def test_an_operator_answers_approvals(
    script: Path, answers: str, expected: list[str], state: str
) -> None:
    result = live(script, "--mode", "ask_risky", "--interactive", answers=answers)
    assert ran(result) == expected
    assert events(result)[-1]["state"] == state
    assert result.exit_code == (0 if state == "completed" else 1)
    assert "Allow host_click Send" in result.stderr


def test_guide_mode_only_annotates(script: Path) -> None:
    result = live(script, "--mode", "guide")
    assert [e["type"] for e in events(result)].count("overlay_hint") == 2 and ran(result) == []


def test_excluded_app_and_fast_command(script: Path) -> None:
    result = live(script, "--mode", "drive", "--exclude-app", "Notes")
    assert ran(result) == [] and "excluded_app" in result.stdout
    fast = runner.invoke(
        app, ["live", "scroll down", "--provider", "scripted", "--fake-desktop", "--mode", "drive"]
    )
    assert fast.exit_code == 0 and "step_completed host_scroll" in fast.stdout


@pytest.mark.parametrize(
    ("options", "code"),
    [
        (["--mode", "yolo"], "mission_validation_error"),
        (["--provider", "openai"], "configuration_error"),
        (["--browser-mode", "cdp_attach"], "mission_validation_error"),
        (["--browser-mode", "persistent_profile"], "mission_validation_error"),
        (["--protocol", "xml"], "configuration_error"),
        ([], "provider_required"),
    ],
)
def test_bad_options_fail_before_anything_runs(options: list[str], code: str) -> None:
    provider = [] if not options or "--provider" in options else ["--provider", "scripted"]
    result = runner.invoke(app, ["live", "x", "--json-events", *provider, *options])
    assert result.exit_code == 1
    assert json.loads(result.stdout)["code"] == code


def test_labels_cannot_control_the_terminal() -> None:
    assert _printable("Bold\x1b[2J\nAllowed") == "Bold [2J Allowed"
