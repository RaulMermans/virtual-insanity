"""Local Ollama provider. Never falls back to cloud inference."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import urlparse

from virtual_insanity.core.errors import InvalidModelResponseError, ProviderError
from virtual_insanity.models.base import (
    ModelCompletion,
    ModelProviderDescriptor,
    ModelRequest,
    sanitize_provider_error,
)

DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


def is_local_base_url(url: str) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return host in LOCAL_HOSTS


def parse_model_json(text: str) -> dict[str, Any]:
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        raise InvalidModelResponseError("model response was not structured JSON")
    try:
        payload = json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise InvalidModelResponseError("model response was not structured JSON") from exc
    if not isinstance(payload, dict):
        raise InvalidModelResponseError("model response JSON must be an object")
    return payload


def completion_from_payload(payload: dict[str, Any], *, model_id: str) -> ModelCompletion:
    kind = payload.get("kind")
    if kind == "tool":
        tool_id = payload.get("tool_id")
        arguments = payload.get("arguments", {})
        if not isinstance(tool_id, str) or not tool_id:
            raise InvalidModelResponseError("tool proposal missing tool_id")
        if not isinstance(arguments, dict):
            raise InvalidModelResponseError("tool arguments must be an object")
        return ModelCompletion(
            kind="tool",
            provider="ollama",
            model_id=model_id,
            tool_id=tool_id,
            arguments=arguments,
        )
    if kind == "finish":
        answer = payload.get("answer")
        if answer is not None and not isinstance(answer, str):
            raise InvalidModelResponseError("finish answer must be a string")
        return ModelCompletion(
            kind="finish",
            provider="ollama",
            model_id=model_id,
            answer=answer,
            unsupported=bool(payload.get("unsupported", False)),
        )
    raise InvalidModelResponseError("model response kind must be tool or finish")


class OllamaProvider:
    def __init__(
        self,
        model_id: str,
        *,
        base_url: str = DEFAULT_OLLAMA_URL,
        timeout_seconds: float = 30.0,
    ) -> None:
        if not is_local_base_url(base_url):
            raise ProviderError("ollama provider only accepts a local base URL")
        self.model_id = model_id
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    def _http_json(
        self, path: str, payload: dict[str, Any] | None, timeout: float
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            url,
            data=data,
            method="GET" if payload is None else "POST",
            headers={"Content-Type": "application/json", "Accept": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.URLError as exc:
            raise sanitize_provider_error(exc) from exc
        except TimeoutError as exc:
            raise ProviderError("provider timed out", code="provider_timeout") from exc
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ProviderError("provider returned non-JSON") from exc
        if not isinstance(parsed, dict):
            raise ProviderError("provider returned a non-object JSON payload")
        return parsed

    def _listed_models(self, timeout: float) -> set[str]:
        payload = self._http_json("/api/tags", None, timeout=min(timeout, 2.0))
        models = payload.get("models", [])
        names: set[str] = set()
        if isinstance(models, list):
            for item in models:
                if isinstance(item, dict):
                    name = item.get("name")
                    if isinstance(name, str):
                        names.add(name)
        return names

    def describe(self) -> ModelProviderDescriptor:
        configured = bool(self.model_id)
        reachable = False
        operational = False
        try:
            names = self._listed_models(timeout=2.0)
            reachable = True
            operational = configured and self.model_id in names
        except ProviderError:
            reachable = False
            operational = False
        return ModelProviderDescriptor(
            configured=configured,
            reachable=reachable,
            operational=operational,
            provider="ollama",
            model_id=self.model_id,
            live_inference_supported=True,
            capabilities=("structured_actions", "local_inference"),
        )

    def complete(self, request: ModelRequest) -> ModelCompletion:
        descriptor = self.describe()
        if not descriptor.reachable:
            raise ProviderError("ollama is not reachable")
        if not descriptor.operational:
            raise ProviderError("configured ollama model is not operational")
        tools = ", ".join(request.tool_ids) or "(none)"
        system = (
            "You are Virtual Insanity's bounded planner. "
            "Return JSON only. Do not return chain-of-thought. "
            'Schema: {"kind":"tool","tool_id":"<id>","arguments":{}} '
            'or {"kind":"finish","answer":"<string>","unsupported":false}. '
            f"Allowed tools: {tools}. "
            "Never propose shell, eval, exec, filesystem, browser, or desktop actions."
        )
        user_parts = [f"Objective: {request.objective}"]
        if request.observations:
            user_parts.append(f"Observations: {json.dumps(request.observations)}")
        if request.last_error_class:
            user_parts.append(f"Recover from error class: {request.last_error_class}")
        payload = {
            "model": self.model_id,
            "stream": False,
            "format": "json",
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": "\n".join(user_parts)},
            ],
            "options": {"temperature": 0},
        }
        try:
            body = self._http_json("/api/chat", payload, timeout=request.timeout_seconds)
        except ProviderError:
            raise
        except Exception as exc:
            raise sanitize_provider_error(exc) from exc
        message = body.get("message") if isinstance(body.get("message"), dict) else {}
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str):
            raise InvalidModelResponseError("ollama response missing message content")
        parsed = parse_model_json(content)
        completion = completion_from_payload(parsed, model_id=self.model_id)
        usage = body.get("prompt_eval_count"), body.get("eval_count")
        prompt_tokens = usage[0] if isinstance(usage[0], int) else 0
        completion_tokens = usage[1] if isinstance(usage[1], int) else 0
        return completion.model_copy(
            update={"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens}
        )
