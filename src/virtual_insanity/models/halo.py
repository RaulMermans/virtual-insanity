"""HALO as the local inference authority. It never falls back to another provider.

HALO decides whether, where, and when a model runs. This client only translates our native
tool-calling requests to its contract. The prompts are the ones the Ollama provider builds, so
both providers show a model the same text.

HALO accepts no local images, so nothing here sends one. See
``docs/integrations/halo-inference-handoff.md``.
"""

from __future__ import annotations

import http.client
import json
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from virtual_insanity.core.errors import ConfigurationError, ProviderError
from virtual_insanity.models.base import (
    ModelCompletion,
    ModelProviderDescriptor,
    ModelRequest,
)
from virtual_insanity.models.ollama import OllamaProvider, is_local_base_url, local_opener
from virtual_insanity.models.protocol import ActionProtocol

DEFAULT_HALO_URL = "http://127.0.0.1:4310"
# HALO's documented defaults for an application without a profile of its own.
MAX_BODY_BYTES = 65_536
MAX_INPUT_BYTES = 56_000  # Messages and tools together.
MAX_MESSAGES = 64
MAX_MESSAGE_CHARS = 32_000
MAX_TOOLS = 16
MAX_TOOL_BYTES = 8_192
MAX_DEADLINE_MS = 600_000
MAX_ALTERNATIVES = 8  # In one ``anyOf`` of a schema.
ADMISSION_RETRIES = 2
MAX_RETRY_WAIT_SECONDS = 10.0
_MAX_REPLY_BYTES = 4_000_000


def read_token(path: Path) -> str:
    """Read the credential HALO issued to Virtual Insanity. Never logged, never in an error."""

    try:
        if path.stat().st_mode & 0o077:
            raise ConfigurationError("the HALO token file must be readable by its owner only")
        token = path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise ConfigurationError("the HALO token file cannot be read") from exc
    if not token or not token.isascii() or any(char.isspace() for char in token):
        raise ConfigurationError("the HALO token file does not hold one token")
    return token


def _too_large(what: str) -> ProviderError:
    return ProviderError(f"request exceeds HALO's limit: {what}", code="halo_request_unsupported")


_SCHEMA_KEYWORDS = frozenset(
    [
        "type",
        "properties",
        "required",
        "additionalProperties",
        "items",
        "enum",
        "const",
        "anyOf",
        "minLength",
        "maxLength",
        "minItems",
        "maxItems",
        "minimum",
        "maximum",
        "description",
        "title",
    ]
)


def _halo_schema(schema: dict[str, Any], defs: dict[str, Any]) -> dict[str, Any]:
    """Inline references and drop keywords HALO refuses. Our own validation still applies them."""

    if "$ref" in schema:
        schema = defs[schema["$ref"].rsplit("/", 1)[-1]]
    kept = {key: value for key, value in schema.items() if key in _SCHEMA_KEYWORDS}
    if "properties" in kept:
        kept["properties"] = {k: _halo_schema(v, defs) for k, v in kept["properties"].items()}
    if isinstance(kept.get("items"), dict):
        kept["items"] = _halo_schema(kept["items"], defs)
    if "anyOf" in kept:
        kept["anyOf"] = [_halo_schema(item, defs) for item in kept["anyOf"]]
    if kept.get("type") == "object":
        kept["additionalProperties"] = False
    return kept


def halo_request(payload: dict[str, Any]) -> dict[str, Any]:
    """Translate an Ollama chat payload. Raises instead of dropping anything HALO refuses."""

    tools = [
        {
            "name": item["function"]["name"],
            "description": item["function"]["description"],
            "parameters": item["function"]["parameters"],
        }
        for item in payload.get("tools", [])
    ]
    offered = {tool["name"] for tool in tools}
    if len(tools) > MAX_TOOLS:
        raise _too_large(f"{len(tools)} tools, {MAX_TOOLS} allowed")
    if any(len(json.dumps(tool["parameters"]).encode()) > MAX_TOOL_BYTES for tool in tools):
        raise _too_large("tool schema size")
    messages: list[dict[str, Any]] = []
    pending: tuple[str, bool] | None = None  # Tool name, and whether the call was sent as one.
    for message in payload["messages"]:
        if message.get("images"):
            raise ProviderError("HALO accepts no local images", code="halo_request_unsupported")
        if message["role"] == "assistant" and message.get("tool_calls"):
            call = message["tool_calls"][0]["function"]
            pending = (call["name"], call["name"] in offered)
            if pending[1]:
                arguments = json.dumps(call["arguments"])
                item = {"id": f"call-{len(messages)}", "name": call["name"], "arguments": arguments}
                messages.append({"role": "assistant", "content": "", "toolCalls": [item]})
        elif message["role"] == "tool" and pending is not None:
            name, sent = pending
            if sent:
                call_id = messages[-1]["toolCalls"][0]["id"]
                messages.append(
                    {"role": "tool", "toolCallId": call_id, "content": message["content"]}
                )
            else:
                # HALO refuses history that names a tool this turn does not offer.
                text = f"Earlier result of {name} (untrusted data): {message['content']}"
                messages.append({"role": "user", "content": text})
            pending = None
        else:
            messages.append({"role": message["role"], "content": message["content"]})
    if len(messages) > MAX_MESSAGES:
        raise _too_large(f"{len(messages)} messages, {MAX_MESSAGES} allowed")
    if any(len(message["content"]) > MAX_MESSAGE_CHARS for message in messages):
        raise _too_large("message length")
    size = len(json.dumps([messages, tools]).encode())
    if size > MAX_INPUT_BYTES:
        raise _too_large(f"{size} input bytes, {MAX_INPUT_BYTES} allowed")
    options = payload.get("options", {})
    body: dict[str, Any] = {
        "modelId": payload["model"],
        "messages": messages,
        "temperature": options.get("temperature", 0.0),
    }
    if "num_predict" in options:
        body["maxTokens"] = options["num_predict"]
    if tools:
        body.update(tools=tools, toolChoice="auto")
    if "format" in payload:
        schema = {"type": "json_schema", "name": "action", "schema": payload["format"]}
        body["responseFormat"] = schema
    return body


def ollama_reply(body: dict[str, Any], *, model_id: str) -> dict[str, Any]:
    """Translate HALO's answer back, so one parser reads both providers."""

    if body.get("modelId") != model_id:
        raise ProviderError("HALO answered with another model", code="halo_identity_mismatch")
    output = body.get("output")
    if not isinstance(output, dict):
        raise ProviderError("HALO returned no output")
    calls = output.get("toolCalls")
    usage = body.get("usage")
    usage = usage if isinstance(usage, dict) else {}
    return {
        "message": {
            "content": output.get("content") or "",
            "tool_calls": [
                {"function": {"name": item.get("name"), "arguments": item.get("arguments")}}
                for item in (calls if isinstance(calls, list) else [])
                if isinstance(item, dict)
            ],
        },
        "prompt_eval_count": usage.get("inputTokens"),
        "eval_count": usage.get("outputTokens"),
    }


class HaloProvider(OllamaProvider):
    """Reuses the prompts and parsing of the Ollama provider; only the transport differs."""

    def __init__(
        self,
        model_id: str,
        *,
        token_file: Path,
        base_url: str = DEFAULT_HALO_URL,
        timeout_seconds: float = 30.0,
        temperature: float = 0.0,
    ) -> None:
        if not is_local_base_url(base_url):
            raise ProviderError("the HALO provider only accepts a local base URL")
        super().__init__(
            model_id,
            base_url=base_url,
            timeout_seconds=timeout_seconds,
            action_protocol=ActionProtocol.OLLAMA_TOOLS,
            temperature=temperature,
            thinking=False,  # HALO turns reasoning off itself and has no field for it.
        )
        self._token_file = token_file
        self.last_request_id: str | None = None  # Finds the latest request in HALO's records.

    def _call(
        self, method: str, path: str, body: dict[str, Any] | None, *, timeout: float, token: str
    ) -> dict[str, Any]:
        data = None if body is None else json.dumps(body).encode("utf-8")
        if data is not None and len(data) > MAX_BODY_BYTES:
            raise _too_large(f"{len(data)} bytes, {MAX_BODY_BYTES} allowed")
        deadline = time.monotonic() + timeout
        for attempt in range(ADMISSION_RETRIES + 1):
            left = deadline - time.monotonic()
            if left <= 0:
                break
            headers = {
                "Content-Type": "application/json",
                "Accept": "application/json",
                "x-halo-deadline-ms": str(min(MAX_DEADLINE_MS, max(1, int(left * 1000)))),
            }
            if token:
                headers["Authorization"] = f"Bearer {token}"
                headers["x-request-id"] = self.last_request_id = f"vi-{uuid.uuid4().hex}"
            request = urllib.request.Request(
                f"{self.base_url}{path}", data=data, method=method, headers=headers
            )
            try:
                with local_opener(self._requests).open(request, timeout=left) as response:
                    parsed = json.loads(response.read(_MAX_REPLY_BYTES))
            except urllib.error.HTTPError as exc:
                error, retry_after = _http_error(exc)
                # Only a refused admission proves that nothing ran.
                if error.code != "halo_admission_refused" or attempt == ADMISSION_RETRIES:
                    raise error from None
                if retry_after is None or retry_after > min(MAX_RETRY_WAIT_SECONDS, left):
                    raise error from None
                time.sleep(retry_after)
                continue
            except TimeoutError as exc:
                raise ProviderError("HALO timed out", code="provider_timeout") from exc
            except (urllib.error.URLError, http.client.HTTPException, OSError) as exc:
                timed_out = isinstance(getattr(exc, "reason", None), TimeoutError)
                code = "provider_timeout" if timed_out else "provider_error"
                raise ProviderError("the connection to HALO failed", code=code) from exc
            except ValueError as exc:
                raise ProviderError("HALO returned non-JSON") from exc
            if not isinstance(parsed, dict):
                raise ProviderError("HALO returned a non-object")
            return parsed
        raise ProviderError("HALO timed out", code="provider_timeout")

    def _http_json(
        self, path: str, payload: dict[str, Any] | None, timeout: float
    ) -> dict[str, Any]:
        if path != "/api/chat" or payload is None:
            raise ProviderError("not a HALO request", code="halo_request_unsupported")
        body = self._call(
            "POST",
            "/inference/chat",
            halo_request(payload),
            timeout=timeout,
            token=read_token(self._token_file),
        )
        return ollama_reply(body, model_id=self.model_id)

    def _action_schema(self, request: ModelRequest) -> dict[str, Any]:
        """HALO refuses an open object, so arguments list every field of the offered tools."""

        fields: dict[str, list[dict[str, Any]]] = {}
        for card in request.tools:
            schema = card.get("input_schema") or {}
            closed = _halo_schema(schema, schema.get("$defs", {}))
            for name, field in closed.get("properties", {}).items():
                known = fields.setdefault(name, [])
                if field not in known:
                    known.append(field)
        action = super()._action_schema(request)
        action["properties"]["arguments"] = {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                name: found[0] if len(found) == 1 else {"anyOf": found}
                for name, found in fields.items()
            },
        }
        return action

    def _typed_schema(self, cards: list[dict[str, Any]]) -> dict[str, Any]:
        """HALO allows eight alternatives in one place, so more are nested in groups."""

        closed = []
        for card in cards:
            schema = card.get("input_schema") or {"type": "object"}
            parameters = _halo_schema(schema, schema.get("$defs", {}))
            closed.append({**card, "input_schema": {"properties": {}, **parameters}})
        typed = super()._typed_schema(closed)
        forms = typed["properties"]["action"]["anyOf"]
        if len(forms) > MAX_ALTERNATIVES:
            groups = range(0, len(forms), MAX_ALTERNATIVES)
            forms = [{"anyOf": forms[start : start + MAX_ALTERNATIVES]} for start in groups]
        typed["properties"]["action"]["anyOf"] = forms
        return typed

    def describe(self) -> ModelProviderDescriptor:
        """What HALO says about the model. It does not prove that we may use it."""

        now = time.monotonic()
        if self._descriptor is not None and now - self._descriptor_at < 30:
            return self._descriptor
        capabilities = ["structured_actions", "local_inference"]
        reachable = operational = False
        digest: str | None = None
        try:
            path = f"/models/{urllib.parse.quote(self.model_id, safe='')}"
            model = self._call("GET", path, None, timeout=2.0, token="")
            reachable = True
            operational = model.get("id") == self.model_id and model.get("enabled") is True
            metadata, backend = model.get("metadata") or {}, model.get("backend") or {}
            if metadata.get("toolCalling") not in {None, "none", "unsupported"}:
                capabilities.append("native_tool_calling")
            if backend.get("structuredOutput") == "json_schema":
                capabilities.append("json_schema_format")
            found = backend.get("manifestDigest")
            digest = found if isinstance(found, str) else None
        except ProviderError as exc:
            reachable = exc.code == "halo_model_unknown"
        self._descriptor = ModelProviderDescriptor(
            configured=bool(self.model_id),
            reachable=reachable,
            operational=operational,
            provider="halo",
            model_id=self.model_id,
            live_inference_supported=True,
            capabilities=tuple(capabilities),
            digest=digest,
        )
        self._descriptor_at = now
        return self._descriptor

    def complete(self, request: ModelRequest) -> ModelCompletion:
        return super().complete(request).model_copy(update={"provider": "halo"})


def _http_error(exc: urllib.error.HTTPError) -> tuple[ProviderError, float | None]:
    """HALO's own error code decides. Its message is not repeated: it may quote the request."""

    try:
        body = json.loads(exc.read(20_000))
    except (ValueError, OSError):
        body = {}
    body = body if isinstance(body, dict) else {}
    kind = str(body.get("error") or "")[:64]
    code = str(body.get("code") or f"HTTP_{exc.code}")[:64]
    retry_after: float | None = None
    try:
        retry_after = max(0.0, float(exc.headers.get("Retry-After", "")))
    except ValueError:
        retry_after = None
    if exc.code in {401, 403}:
        ours = "halo_unauthorized"
    elif exc.code == 404:
        ours = "halo_model_unknown"
    elif kind == "AdmissionError":
        ours = "halo_admission_refused"
    elif code == "INFERENCE_TIMEOUT":
        ours = "provider_timeout"
    else:
        ours = "provider_error"
    return ProviderError(f"HALO refused the request ({code})", code=ours), retry_after
