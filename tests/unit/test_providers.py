from __future__ import annotations

import json
from typing import Any

import pytest

from virtual_insanity.config import Settings
from virtual_insanity.core.errors import (
    ConfigurationError,
    InvalidModelResponseError,
    ProviderError,
)
from virtual_insanity.models import ollama as ollama_module
from virtual_insanity.models.base import (
    ModelCompletion,
    ModelProviderDescriptor,
    ModelRequest,
    UnconfiguredModelProvider,
)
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


@pytest.mark.parametrize(
    ("answer", "page", "refused"),
    [
        ("[Strongest Segment]", None, True),
        ("<concise requested value only>", None, True),
        ("[Draft]", {"title": "[Draft]"}, False),
        ("[1, 2]", None, False),
        ("Cloud", None, False),
    ],
)
def test_a_repair_may_not_answer_with_a_placeholder(
    answer: str, page: dict[str, str] | None, refused: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    from virtual_insanity.models.base import ModelRequest

    reply = {"kind": "finish", "answer": answer, "disposition": "answer_produced"}
    body = {"message": {"content": json.dumps(reply)}}
    monkeypatch.setattr("virtual_insanity.models.ollama.ollama_json", lambda *_, **__: body)
    request = ModelRequest(run_id="r", objective="o", timeout_seconds=1, current_page=page)
    provider = OllamaProvider("m")
    if refused:
        with pytest.raises(InvalidModelResponseError):
            provider._complete_repair(request)
    else:
        assert provider._complete_repair(request).answer == answer


def test_live_finish_wording_does_not_reach_the_agent() -> None:
    """The agent and GAIA prompts are frozen here; live sessions bring their own wording."""

    import hashlib

    from virtual_insanity.models import ollama, protocol

    shown = [
        protocol.native_tool_definitions([]),
        ollama.SYSTEM_NATIVE,
        ollama.SYSTEM_V1,
        ollama.SYSTEM_V2,
        ollama._native_system_prompt({}),
    ]
    digest = hashlib.sha256(json.dumps(shown, sort_keys=True).encode()).hexdigest()
    assert digest == "11bd145296cd95529729ddfe785a02862bb6056f8b0b9f14f2cf3307f18abe13"
    live = protocol.native_tool_definitions([], finish_description="live")
    assert live[-1]["function"]["description"] == "live"


NATIVE = ModelProviderDescriptor(configured=True, capabilities=("native_tool_calling",))


def _live_request(**fields: object) -> Any:
    from virtual_insanity.desktop.host_driver import _TOOLS
    from virtual_insanity.models.base import ModelRequest

    cards = [
        {"tool_id": name, "description": text, "input_schema": schema.model_json_schema()}
        for name, (schema, text) in _TOOLS.items()
    ]
    return ModelRequest(
        run_id="r", objective="o", timeout_seconds=1, tools=cards, structured=True, **fields
    )


@pytest.mark.parametrize(
    "content",
    [
        "I pressed Bold, but nothing changed.",
        'Done. {"action":{"kind":"tool","tool_id":"host_click","arguments":{"node_id":"a"}}}',
        '{"kind":"tool","tool_id":"host_click","arguments":{}}',
        '{"action":{"kind":"finish","answer":"ok","disposition":',
        '{"action":{"kind":"finish","answer":"ok","disposition":"objective_completed"}}',
        '{"action":{"kind":"finish","answer":"The door stayed locked.",'
        '"requested_result":"missing","disposition":"objective_completed"}}',
        '{"action":{"kind":"finish","answer":"Only 9 of 12 were imported.",'
        '"requested_result":"missing","disposition":"answer_produced"}}',
        "",
    ],
)
def test_a_live_reply_that_is_not_exactly_one_action_is_refused(
    content: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An action quoted inside prose must never run."""

    provider = OllamaProvider("m", action_protocol="ollama_tools")
    monkeypatch.setattr(provider, "_http_json", lambda *_, **__: {"message": {"content": content}})
    with pytest.raises(InvalidModelResponseError):
        provider._complete_native(_live_request(), NATIVE)


def test_a_live_turn_sends_one_closed_form_per_tool(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = OllamaProvider("m", action_protocol="ollama_tools")
    sent: list[dict[str, Any]] = []
    action = {"kind": "tool", "tool_id": "host_click", "arguments": {"node_id": "a"}}

    def reply(_: str, payload: dict[str, Any], **__: object) -> dict[str, Any]:
        sent.append(payload)
        return {"message": {"content": json.dumps({"action": action})}}

    monkeypatch.setattr(provider, "_http_json", reply)
    request = _live_request()
    done = provider._complete_native(request, NATIVE)
    assert (done.tool_id, done.arguments) == ("host_click", {"node_id": "a"})
    forms = sent[0]["format"]["properties"]["action"]["anyOf"]
    names = [form["properties"].get("tool_id", {}).get("enum") for form in forms]
    assert names == [[card["tool_id"]] for card in request.tools] + [None, None]
    order = ["kind", "answer", "requested_result", "disposition"]
    assert list(forms[-1]["properties"]) == order
    assert list(sent[0]["format"]["properties"]) == ["open_step", "action"]
    with pytest.raises(InvalidModelResponseError):  # Without the schema only a real call counts.
        provider._complete_native(request.model_copy(update={"structured": False}), NATIVE)
    assert "format" not in sent[1] and "JSON object" not in sent[1]["messages"][0]["content"]


def test_earlier_actions_are_shown_in_the_form_the_reply_must_have() -> None:
    call = {"function": {"name": "host_click", "arguments": {"node_id": "ok"}}}
    history = [
        {"role": "user", "content": "Objective: x"},
        {"role": "assistant", "content": "", "tool_calls": [call]},
        {"role": "tool", "content": "{}"},
    ]
    shown = ollama_module.typed_history(history)
    assert not any(message.get("tool_calls") or message["role"] == "tool" for message in shown)
    assert json.loads(shown[1]["content"])["action"] == {
        "kind": "tool",
        "tool_id": "host_click",
        "arguments": {"node_id": "ok"},
    }
    assert "untrusted data" in shown[2]["content"]
