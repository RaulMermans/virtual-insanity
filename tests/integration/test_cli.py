from __future__ import annotations

import json

from typer.testing import CliRunner

from virtual_insanity import __version__
from virtual_insanity.cli import app

runner = CliRunner()


def test_help() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "Virtual Insanity" in result.stdout


def test_version() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.stdout


def test_doctor_json() -> None:
    result = runner.invoke(app, ["doctor", "--json"])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    names = {check["name"] for check in payload["checks"]}
    assert "langgraph_compile" in names
    assert "privacy_defaults" in names


def test_dry_run_json() -> None:
    result = runner.invoke(app, ["run", "Hello World", "--dry-run", "--json"])
    assert result.exit_code == 0, result.stdout + result.stderr
    payload = json.loads(result.stdout)
    assert payload["status"] == "dry_run_completed"
    assert payload["dry_run"] is True
    assert payload["steps_executed"] >= 1


def test_invalid_request_nonzero() -> None:
    result = runner.invoke(app, ["run", "   ", "--dry-run"])
    assert result.exit_code != 0


def test_live_run_nonzero() -> None:
    result = runner.invoke(app, ["run", "Hello World", "--json"])
    assert result.exit_code != 0
    payload = json.loads(result.stdout)
    assert payload["status"] == "blocked"
