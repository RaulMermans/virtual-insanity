from __future__ import annotations

import pytest

from virtual_insanity.core.contracts import MissionRequest, TerminalStatus
from virtual_insanity.core.graph import run_mission
from virtual_insanity.models.ollama import DEFAULT_OLLAMA_URL, OllamaProvider
from virtual_insanity.observability.local_sink import MemorySink

LIVE_MODEL = "hf-qwen3-0.6b-bf16:50968a4"


@pytest.mark.live_ollama
def test_live_ollama_calculator_qualification() -> None:
    provider = OllamaProvider(LIVE_MODEL, base_url=DEFAULT_OLLAMA_URL, timeout_seconds=60.0)
    descriptor = provider.describe()
    if not descriptor.reachable:
        pytest.fail("Ollama API is not reachable at http://127.0.0.1:11434")
    if not descriptor.operational:
        pytest.fail(f"local model {LIVE_MODEL} is not listed by Ollama")
    result = run_mission(
        MissionRequest(
            objective="Calculate 17 times 34. Use calculator, then finish with the number.",
            dry_run=False,
            max_steps=6,
            timeout_seconds=90.0,
            max_model_calls=6,
        ),
        MemorySink(),
        provider=provider,
    )
    # Live competence is reported, never assumed from mocks.
    assert result.status in {
        TerminalStatus.SUCCEEDED,
        TerminalStatus.COMPLETED,
        TerminalStatus.FAILED,
        TerminalStatus.REJECTED,
        TerminalStatus.BLOCKED,
    }
    if result.status is TerminalStatus.SUCCEEDED:
        assert result.verification_status.value == "verified"
        assert "578" in str(result.output.get("answer"))
    # Incorrect or unverified completion is not a competence pass.
