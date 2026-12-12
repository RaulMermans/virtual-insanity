from __future__ import annotations

from pathlib import Path

from virtual_insanity.config import load_settings
from virtual_insanity.core.contracts import MissionRequest, TerminalStatus
from virtual_insanity.core.graph import run_mission
from virtual_insanity.execution.policy import load_policy
from virtual_insanity.models.scripted import ScriptedProvider
from virtual_insanity.observability.local_sink import MemorySink


def test_vi_policy_path_applies_to_run_mission(tmp_path: Path, monkeypatch: object) -> None:
    policy = tmp_path / "closed.yaml"
    policy.write_text(
        "version: 1\ndefault_authority: read_only\nallow_external_side_effects: false\n"
        "allow_non_dry_run: false\nallow_workspace_write: false\n"
        "supported_modalities: [programmatic]\nsupported_tools: [calculator]\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("VI_POLICY_PATH", str(policy))  # type: ignore[attr-defined]
    settings = load_settings()
    loaded = load_policy(settings.resolved_policy_path())
    assert loaded.allow_non_dry_run is False
    result = run_mission(
        MissionRequest(objective="x", dry_run=False),
        MemorySink(),
        provider=ScriptedProvider([]),
        policy=loaded,
    )
    assert result.status is TerminalStatus.BLOCKED
