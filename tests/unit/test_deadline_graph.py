from __future__ import annotations

from virtual_insanity.core.contracts import MissionRequest, TerminalStatus
from virtual_insanity.core.graph import run_mission
from virtual_insanity.models.base import ModelCompletion
from virtual_insanity.models.scripted import ScriptedProvider
from virtual_insanity.observability.local_sink import MemorySink


class FrozenProvider(ScriptedProvider):
    def complete(self, request):  # type: ignore[no-untyped-def]
        import time

        time.sleep(0.2)
        return super().complete(request)


def test_agent_deadline_enforced() -> None:
    provider = FrozenProvider(
        [
            ModelCompletion(
                kind="finish",
                provider="scripted",
                model_id="scripted",
                answer="late",
            )
        ]
    )
    result = run_mission(
        MissionRequest(objective="deadline", dry_run=False, timeout_seconds=0.05, max_steps=4),
        MemorySink(),
        provider=provider,
    )
    assert result.status == TerminalStatus.FAILED
    assert result.error is not None
    assert result.error.code in {
        "budget_exceeded",
        "recovery_exhausted",
        "provider_timeout",
        "provider_error",
    }
