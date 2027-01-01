"""The HALO client against a local stand-in server.

The stand-in copies HALO's documented contract. Passing here proves the client's side only. It
is not evidence that HALO served a request.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from virtual_insanity.config import Settings
from virtual_insanity.core.errors import ConfigurationError, ProviderError
from virtual_insanity.models.base import ModelRequest
from virtual_insanity.models.factory import provider_from_settings
from virtual_insanity.models.halo import _SCHEMA_KEYWORDS, HaloProvider, halo_request
from virtual_insanity.models.protocol import native_messages, native_tool_definitions

MODEL = "x3-model"
CARDS = [{"tool_id": "host_click", "description": "Click.", "input_schema": {"type": "object"}}]


class StandIn:
    def __init__(self) -> None:
        self.replies: list[tuple[int, dict[str, Any], dict[str, str]]] = []
        self.seen: list[tuple[str, dict[str, str], dict[str, Any]]] = []
        stand_in = self

        class Handler(BaseHTTPRequestHandler):
            def _send(self, status: int, body: dict[str, Any], headers: dict[str, str]) -> None:
                data = json.dumps(body).encode()
                self.send_response(status)
                for name, value in {**headers, "Content-Length": str(len(data))}.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:
                model = {
                    "id": MODEL,
                    "enabled": True,
                    "metadata": {"toolCalling": "experimental"},
                    "backend": {"manifestDigest": "abc", "structuredOutput": "json_schema"},
                }
                self._send(200, model, {})

            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                headers = {name.lower(): value for name, value in self.headers.items()}
                stand_in.seen.append((self.path, headers, body))
                self._send(*stand_in.replies.pop(0))

            def log_message(self, *args: object) -> None:
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"


def answer(name: str = "host_click", model: str = MODEL) -> tuple[int, dict[str, Any], dict]:
    call = {"id": "c1", "name": name, "arguments": '{"node_id": "bold"}'}
    body = {
        "modelId": model,
        "output": {"role": "assistant", "content": "", "toolCalls": [call]},
        "finishReason": "tool_calls",
        "usage": {"inputTokens": 10, "outputTokens": 3, "totalTokens": 13},
    }
    return 200, body, {}


def refusal(status: int, error: str, code: str, **headers: str) -> tuple[int, dict, dict]:
    return status, {"error": error, "code": code, "message": "secret-ish"}, headers


@pytest.fixture
def halo() -> Iterator[StandIn]:
    stand_in = StandIn()
    threading.Thread(target=stand_in.server.serve_forever, daemon=True).start()
    yield stand_in
    stand_in.server.shutdown()
    stand_in.server.server_close()


@pytest.fixture
def token(tmp_path: Path) -> Path:
    path = tmp_path / "token"
    path.write_text("test-token\n")
    path.chmod(0o600)
    return path


def ask(halo: StandIn, token: Path) -> Any:
    request = ModelRequest(
        run_id="r", objective="Press Bold", timeout_seconds=5, tools=CARDS, max_output_tokens=100
    )
    return HaloProvider(MODEL, token_file=token, base_url=halo.url).complete(request)


def test_a_request_is_authenticated_bounded_and_identified(halo: StandIn, token: Path) -> None:
    halo.replies = [answer()]
    completion = ask(halo, token)
    assert (completion.kind, completion.tool_id) == ("tool", "host_click")
    assert (completion.provider, completion.model_id) == ("halo", MODEL)
    assert completion.arguments == {"node_id": "bold"} and completion.prompt_tokens == 10
    path, headers, body = halo.seen[0]
    assert path == "/inference/chat" and headers["authorization"] == "Bearer test-token"
    assert headers["x-request-id"].startswith("vi-") and len(headers["x-request-id"]) == 35
    assert 0 < int(headers["x-halo-deadline-ms"]) <= 5000
    assert body["modelId"] == MODEL and body["maxTokens"] == 100
    assert [tool["name"] for tool in body["tools"]] == ["host_click", "finish"]
    assert "think" not in body


@pytest.mark.parametrize(
    ("reply", "code"),
    [
        (refusal(401, "ApplicationAccessError", "APPLICATION_UNAUTHORIZED"), "halo_unauthorized"),
        (refusal(404, "NotFound", "MODEL_NOT_FOUND"), "halo_model_unknown"),
        (refusal(504, "InferenceError", "INFERENCE_TIMEOUT"), "provider_timeout"),
        (refusal(502, "InferenceError", "INFERENCE_PROVIDER_UNAVAILABLE"), "provider_error"),
        (refusal(503, "AdmissionError", "REJECTED_MEMORY_PRESSURE"), "halo_admission_refused"),
        (answer(model="another"), "halo_identity_mismatch"),
    ],
)
def test_a_refusal_is_reported_once_and_never_served_elsewhere(
    halo: StandIn, token: Path, reply: Any, code: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_ollama(*_: Any, **__: Any) -> None:
        raise AssertionError("fell back to Ollama")

    monkeypatch.setattr("virtual_insanity.models.ollama.ollama_json", no_ollama)
    halo.replies = [reply]
    with pytest.raises(ProviderError) as caught:
        ask(halo, token)
    assert caught.value.code == code and len(halo.seen) == 1
    assert "secret-ish" not in str(caught.value) and "test-token" not in str(caught.value)


def test_only_a_refused_admission_is_retried(halo: StandIn, token: Path) -> None:
    busy = refusal(503, "AdmissionError", "REJECTED_QUEUE_FULL", **{"Retry-After": "0"})
    halo.replies = [busy, answer()]
    assert ask(halo, token).kind == "tool" and len(halo.seen) == 2


def test_history_with_a_tool_that_is_not_offered_stays_valid() -> None:
    def seen(tool: str) -> dict[str, Any]:
        return {"tool_id": tool, "ok": True, "arguments": {"a": 1}, "output": {"x": tool}}

    messages = native_messages(
        system="s",
        objective="o",
        observations=[seen("host_click"), seen("gone")],
        last_error_class=None,
        last_error_detail=None,
        remaining=None,
        working_state=None,
    )
    tools = native_tool_definitions(CARDS)
    body = halo_request({"model": MODEL, "messages": messages, "tools": tools})
    roles = [item["role"] for item in body["messages"]]
    assert roles == ["system", "user", "assistant", "tool", "user"]
    call = body["messages"][2]["toolCalls"][0]
    assert call["id"] == body["messages"][3]["toolCallId"] and call["arguments"] == '{"a": 1}'
    assert "gone" in body["messages"][4]["content"]


def test_what_halo_cannot_carry_is_refused_before_sending() -> None:
    picture = {"role": "user", "content": "x", "images": ["…"]}
    long = {"role": "user", "content": "x" * 40_000}
    many = native_tool_definitions([{**CARDS[0], "tool_id": f"t{n}"} for n in range(16)])
    for payload in (
        {"messages": [picture]},
        {"messages": [long]},
        {"messages": [{"role": "user", "content": "x" * 30_000}] * 2},
        {"messages": [], "tools": many},
    ):
        with pytest.raises(ProviderError) as caught:
            halo_request({"model": MODEL, **payload})
        assert caught.value.code == "halo_request_unsupported"


def test_the_token_must_be_private_and_configured(token: Path) -> None:
    settings = {"_env_file": None, "model_provider": "halo", "model_id": MODEL}
    with pytest.raises(ConfigurationError):
        provider_from_settings(Settings(**settings))
    with pytest.raises(ConfigurationError):
        provider_from_settings(Settings(**settings, halo_token_file=token, model_thinking=True))
    provider = provider_from_settings(Settings(**settings, halo_token_file=token))
    assert isinstance(provider, HaloProvider)
    token.chmod(0o644)
    with pytest.raises(ConfigurationError):
        provider._http_json("/api/chat", {"model": MODEL, "messages": []}, 1.0)
    with pytest.raises(ProviderError):
        HaloProvider(MODEL, token_file=token, base_url="http://example.com")


def test_the_schemas_use_only_what_halo_accepts(token: Path) -> None:
    from virtual_insanity.desktop.host_driver import _TOOLS
    from virtual_insanity.tools.registry import get_registry

    cards = [
        {"tool_id": name, "description": text, "input_schema": schema.model_json_schema()}
        for name, (schema, text) in _TOOLS.items()
    ]
    request = ModelRequest(
        run_id="r", objective="o", timeout_seconds=5, tools=cards, tool_ids=list(_TOOLS)
    )
    provider = HaloProvider(MODEL, token_file=token)
    schema = provider._action_schema(request)
    others = [spec.model_tool_card(protocol="json_v2") for spec in get_registry().values()]
    small = [card for card in others if card["tool_id"] not in {"csv_query", "excel_query"}]
    typed = provider._typed_schema([*cards, *small[:6]])

    def check(node: dict[str, Any]) -> None:
        assert set(node) <= _SCHEMA_KEYWORDS and len(node.get("anyOf", [])) <= 8
        assert node.get("type") != "object" or node["additionalProperties"] is False
        children = [*node.get("properties", {}).values(), *node.get("anyOf", [])]
        for child in [*children, *([node["items"]] if "items" in node else [])]:
            check(child)

    def size(node: dict[str, Any]) -> tuple[int, int]:
        children = [*node.get("properties", {}).values(), *node.get("anyOf", [])]
        below = [
            size(child) for child in [*children, *([node["items"]] if "items" in node else [])]
        ]
        return 1 + sum(nodes for nodes, _ in below), 1 + max((deep for _, deep in below), default=0)

    check(schema)
    check(typed)
    nodes, depth = size(typed)
    assert nodes <= 256 and depth <= 8 and len(json.dumps(typed)) < 16_000
    assert "node_id" in schema["properties"]["arguments"]["properties"]
    assert len(json.dumps(schema)) < 16_000
