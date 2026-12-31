from __future__ import annotations

import pytest

from virtual_insanity.config import Settings
from virtual_insanity.core.errors import (
    ConfigurationError,
    InvalidModelResponseError,
    ProviderError,
)
from virtual_insanity.models.base import ModelCompletion, ModelRequest, UnconfiguredModelProvider
from virtual_insanity.models.factory import provider_from_settings
from virtual_insanity.models.ollama import (
    OllamaProvider,
    action_schema_v2,
    completion_from_payload,
    is_local_base_url,
    parse_model_json,
)
from virtual_insanity.models.protocol import ActionProtocol
from virtual_insanity.models.scripted import ScriptedProvider


def test_scripted_provider_returns_queued_completions() -> None:
    provider = ScriptedProvider(
        [
            ModelCompletion(
                kind="finish",
                provider="scripted",
                model_id="scripted",
                answer="ok",
            )
        ]
    )
    result = provider.complete(ModelRequest(run_id="abcdefgh", objective="x", timeout_seconds=1.0))
    assert result.answer == "ok"
    with pytest.raises(ProviderError):
        provider.complete(ModelRequest(run_id="abcdefgh", objective="x", timeout_seconds=1.0))


def test_unconfigured_cannot_complete() -> None:
    with pytest.raises(ProviderError):
        UnconfiguredModelProvider().complete(
            ModelRequest(run_id="abcdefgh", objective="x", timeout_seconds=1.0)
        )


def test_cloud_disabled_by_default() -> None:
    settings = Settings(model_provider="openai", model_id="gpt", allow_cloud_inference=False)
    with pytest.raises(ConfigurationError, match="cloud inference is disabled"):
        provider_from_settings(settings)


def test_cloud_not_used_as_fallback() -> None:
    settings = Settings(model_provider="openai", model_id="gpt", allow_cloud_inference=True)
    with pytest.raises(ConfigurationError, match="not implemented"):
        provider_from_settings(settings)


def test_ollama_rejects_non_local_url() -> None:
    assert is_local_base_url("http://127.0.0.1:11434")
    assert not is_local_base_url("https://api.openai.com")


def test_structured_json_parser() -> None:
    payload = parse_model_json('noise {"kind":"finish","answer":"578"}')
    completion = completion_from_payload(payload, model_id="local")
    assert completion.kind == "finish"
    assert completion.answer == "578"
    with pytest.raises(InvalidModelResponseError):
        parse_model_json("not json")


def test_ollama_default_protocol_is_json_v2() -> None:
    provider = OllamaProvider("qwen3-coder:30b")
    assert provider.action_protocol is ActionProtocol.JSON_V2
    schema = action_schema_v2(["csv_query", "calculator"])
    assert schema["properties"]["tool_id"]["enum"] == ["csv_query", "calculator"]


def test_thinking_models_get_output_headroom() -> None:
    from virtual_insanity.models.base import ModelProviderDescriptor, ModelRequest
    from virtual_insanity.models.ollama import THINKING_TOKEN_ALLOWANCE

    provider = OllamaProvider("thinker")
    request = ModelRequest.model_construct(max_output_tokens=1024)
    assert provider._sampling_options(request)["num_predict"] == 1024
    provider._descriptor = ModelProviderDescriptor(
        configured=True,
        reachable=True,
        operational=True,
        provider="ollama",
        model_id="thinker",
        live_inference_supported=True,
        capabilities=("thinking",),
    )
    assert provider._sampling_options(request)["num_predict"] == 1024 + THINKING_TOKEN_ALLOWANCE
    provider.thinking = False
    assert provider._sampling_options(request)["num_predict"] == 1024


@pytest.mark.parametrize("thinking", [None, True, False])
def test_thinking_is_only_sent_when_configured(
    thinking: bool | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[dict[str, object]] = []
    monkeypatch.setattr(
        "virtual_insanity.models.ollama.ollama_json",
        lambda path, payload, **_: sent.append(payload) or {},
    )
    OllamaProvider("m", thinking=thinking)._http_json("/api/chat", {"model": "m"}, 1.0)
    assert sent == [{"model": "m"} if thinking is None else {"model": "m", "think": thinking}]
