"""Mission plan contract. Plans never grant permissions or change budgets."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from virtual_insanity.core.contracts import KNOWN_CAPABILITIES
from virtual_insanity.core.errors import InvalidModelResponseError

SUBGOAL_ID = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
MAX_SUBGOALS = 8
MIN_SUBGOALS = 1
MAX_TEXT = 400
PLAN_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "objective": {"type": "string"},
        "subgoals": {
            "type": "array",
            "minItems": 1,
            "maxItems": 8,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "id": {"type": "string"},
                    "description": {"type": "string"},
                    "depends_on": {"type": "array", "items": {"type": "string"}},
                    "required_capabilities": {"type": "array", "items": {"type": "string"}},
                    "expected_evidence": {"type": "array", "items": {"type": "string"}},
                    "completion_condition": {"type": "string"},
                },
                "required": ["id", "description", "completion_condition"],
            },
        },
    },
    "required": ["objective", "subgoals"],
}
EVIDENCE_TOOLS: dict[str, frozenset[str]] = {
    "download": frozenset({"browser_download", "web_download"}),
    "artifact": frozenset({"artifact_write"}),
    "file": frozenset(
        {"browser_download", "web_download", "file_read", "pdf_extract", "csv_inspect"}
    ),
    "values": frozenset(
        {
            "browser_extract",
            "csv_query",
            "json_query",
            "pdf_extract",
            "calculator",
            "web_fetch",
        }
    ),
    "page": frozenset({"browser_navigate", "browser_observe", "browser_click", "browser_back"}),
    "source": frozenset({"web_search", "web_fetch", "web_download"}),
}
TOOL_PRIORITY_HINTS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("download", ("browser_download", "browser_click", "workspace_list", "file_read")),
    ("artifact", ("artifact_write", "calculator", "json_query")),
    ("report", ("pdf_extract", "file_read", "csv_query", "calculator")),
    ("calculat", ("calculator", "csv_query", "json_query")),
    ("navigate", ("browser_navigate", "browser_click", "browser_observe")),
    ("page", ("browser_observe", "browser_navigate", "browser_click")),
    ("search", ("web_search", "web_fetch", "web_download")),
    ("research", ("web_search", "web_fetch", "web_download")),
)


class Subgoal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    description: str = Field(min_length=1, max_length=MAX_TEXT)
    depends_on: list[str] = Field(default_factory=list)
    required_capabilities: list[str] = Field(default_factory=list)
    expected_evidence: list[str] = Field(default_factory=list)
    completion_condition: str = Field(min_length=1, max_length=MAX_TEXT)

    @field_validator("id")
    @classmethod
    def id_shape(cls, value: str) -> str:
        name = value.strip().lower()
        if not SUBGOAL_ID.fullmatch(name):
            raise ValueError("subgoal id must be a short identifier")
        return name

    @field_validator("depends_on")
    @classmethod
    def bounded_deps(cls, value: list[str]) -> list[str]:
        if len(value) > MAX_SUBGOALS:
            raise ValueError("too many dependencies")
        return [item.strip().lower() for item in value if item.strip()]

    @field_validator("required_capabilities")
    @classmethod
    def known_caps(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in value:
            name = item.strip().lower()
            if name not in KNOWN_CAPABILITIES:
                raise ValueError(f"unknown capability: {item}")
            if name not in cleaned:
                cleaned.append(name)
        return cleaned

    @field_validator("expected_evidence")
    @classmethod
    def bounded_evidence(cls, value: list[str]) -> list[str]:
        if len(value) > 8:
            raise ValueError("too many expected evidence tokens")
        return [item.strip().lower()[:64] for item in value if item.strip()]


class MissionPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    objective: str = Field(min_length=1, max_length=8_192)
    subgoals: list[Subgoal] = Field(min_length=MIN_SUBGOALS, max_length=MAX_SUBGOALS)

    @model_validator(mode="after")
    def consistent_dependencies(self) -> MissionPlan:
        ids = [item.id for item in self.subgoals]
        if len(ids) != len(set(ids)):
            raise ValueError("subgoal ids must be unique")
        known = set(ids)
        for item in self.subgoals:
            for dep in item.depends_on:
                if dep not in known:
                    raise ValueError(f"unknown dependency: {dep}")
                if dep == item.id:
                    raise ValueError("subgoal cannot depend on itself")
        if _has_cycle(self.subgoals):
            raise ValueError("subgoal dependencies contain a cycle")
        return self


def _has_cycle(subgoals: list[Subgoal]) -> bool:
    edges = {item.id: list(item.depends_on) for item in subgoals}
    visiting: set[str] = set()
    seen: set[str] = set()

    def walk(node: str) -> bool:
        if node in visiting:
            return True
        if node in seen:
            return False
        visiting.add(node)
        for dep in edges.get(node, []):
            if walk(dep):
                return True
        visiting.remove(node)
        seen.add(node)
        return False

    return any(walk(item.id) for item in subgoals)


def parse_mission_plan(payload: object) -> MissionPlan:
    if not isinstance(payload, dict):
        raise InvalidModelResponseError("mission plan must be an object")
    forbidden = {"permission", "permissions", "max_steps", "max_tool_calls", "max_tokens", "policy"}
    extra = set(payload) & forbidden
    if extra:
        raise InvalidModelResponseError("plan cannot grant permissions or alter budgets")
    allowed_sub = {
        "id",
        "description",
        "depends_on",
        "required_capabilities",
        "expected_evidence",
        "completion_condition",
    }
    raw_sub = payload.get("subgoals")
    subgoals: list[dict[str, Any]] = []
    if isinstance(raw_sub, list):
        for item in raw_sub:
            if not isinstance(item, dict):
                continue
            cleaned = {key: item[key] for key in allowed_sub if key in item}
            if "completion_condition" not in cleaned:
                cleaned["completion_condition"] = "collect the expected evidence"
            subgoals.append(cleaned)
    try:
        return MissionPlan.model_validate(
            {"objective": payload.get("objective") or "mission", "subgoals": subgoals}
        )
    except Exception as exc:
        raise InvalidModelResponseError(f"invalid mission plan: {exc}") from exc


def validate_plan_capabilities(plan: MissionPlan, enabled: set[str]) -> None:
    for item in plan.subgoals:
        missing = [cap for cap in item.required_capabilities if cap not in enabled]
        if missing:
            raise InvalidModelResponseError(f"plan requested unauthorized capability: {missing[0]}")


def ready_subgoal_ids(plan: MissionPlan, completed: set[str]) -> list[str]:
    ready: list[str] = []
    for item in plan.subgoals:
        if item.id in completed:
            continue
        if all(dep in completed for dep in item.depends_on):
            ready.append(item.id)
    return ready


def structural_subgoal_complete(
    subgoal: Subgoal,
    *,
    observations: list[dict[str, Any]],
    artifacts: list[dict[str, Any]],
) -> bool:
    tokens = list(subgoal.expected_evidence)
    if not tokens:
        return False
    for token in tokens:
        tools = EVIDENCE_TOOLS.get(token)
        if token == "artifact":
            if not artifacts:
                return False
            continue
        ok_tools = {str(item.get("tool_id")) for item in observations if item.get("ok") is True}
        if tools is not None:
            if ok_tools.isdisjoint(tools):
                return False
            continue
        if token not in ok_tools and not any(
            token in str(item.get("tool_id") or "") for item in observations if item.get("ok")
        ):
            return False
    return True


def prioritize_tool_ids(tool_ids: list[str], subgoal: Subgoal | None) -> list[str]:
    if subgoal is None:
        return tool_ids
    blob = " ".join(
        [subgoal.description, *subgoal.expected_evidence, subgoal.completion_condition]
    ).lower()
    preferred: list[str] = []
    for hint, tools in TOOL_PRIORITY_HINTS:
        if hint in blob:
            preferred.extend(tools)
    ordered: list[str] = []
    seen: set[str] = set()
    for tool_id in [*preferred, *tool_ids]:
        if tool_id in tool_ids and tool_id not in seen:
            ordered.append(tool_id)
            seen.add(tool_id)
    return ordered
