"""Trusted eval helpers. Expected answers never go to the model prompt."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from virtual_insanity.core.contracts import (
    AnswerAcceptance,
    MissionRequest,
    MissionResult,
    OutputContract,
)

ROOT = Path(__file__).resolve().parents[1]


def resolve_inputs(paths: list[str], *, root: Path = ROOT) -> list[str]:
    resolved: list[str] = []
    for item in paths:
        path = Path(item)
        resolved.append(str(path if path.is_absolute() else (root / path).resolve()))
    return resolved


def runtime_request(case: dict[str, Any], *, attach_acceptance: bool) -> MissionRequest:
    payload: dict[str, Any] = {
        "objective": case["objective"],
        "dry_run": False,
        "max_steps": case.get("max_steps", 12),
        "timeout_seconds": case.get("timeout_seconds", 30),
        "max_model_calls": case.get("max_model_calls", case.get("max_steps", 12)),
        "max_tool_calls": case.get("max_tool_calls", case.get("max_steps", 12)),
        "max_tokens": case.get(
            "max_tokens",
            100_000 if case.get("enable_browser") else 32_768,
        ),
        "input_paths": resolve_inputs(case.get("input_paths", [])),
        "workspace_write": case.get("workspace_write", False),
        "enable_browser": case.get("enable_browser", False),
        "enable_research": case.get("enable_research", False),
        "enable_visual": case.get("enable_visual", False),
        "desktop_transfer": case.get("desktop_transfer", False),
        "adaptive_routing": case.get("adaptive_routing", False),
        "allowed_modalities": case.get("allowed_modalities"),
        "required_capabilities": list(case.get("required_capabilities") or []),
        "visual_only": case.get("visual_only", False),
        "visual_apps": list(case.get("visual_apps") or []),
        "visual_layout_seed": int(case.get("visual_layout_seed") or 1),
        "metadata": {
            "task_id": str(case.get("id", "task"))[:128],
            "suite": str(case.get("suite", "eval"))[:128],
            "split": str(case.get("split", "dev"))[:128],
        },
    }
    if case.get("output_dir"):
        payload["output_dir"] = case["output_dir"]
    if attach_acceptance and isinstance(case.get("acceptance"), dict):
        payload["acceptance"] = AnswerAcceptance.model_validate(case["acceptance"])
    elif attach_acceptance and "expect_answer" in case:
        payload["acceptance"] = AnswerAcceptance(exact=str(case["expect_answer"]))
    if attach_acceptance and case.get("grader_id"):
        payload["grader_id"] = case["grader_id"]
    if case.get("output_schema"):
        payload["output_schema"] = OutputContract.model_validate(case["output_schema"])
    if case.get("fixture_root"):
        payload["fixture_root"] = str(resolve_inputs([str(case["fixture_root"])])[0])
    if case.get("visual_mission"):
        payload["visual_mission"] = case["visual_mission"]
    return MissionRequest.model_validate(payload)


ARTIFACT_GRADERS = frozenset({"artifact_text", "financial", "hybrid_financial"})


def resolve_eval_workspace(
    result: MissionResult,
    *,
    data_dir: Path | None = None,
) -> tuple[Path | None, str]:
    """Use the same resolved data dir as the runtime. Never require VI_DATA_DIR."""

    if data_dir is None:
        from virtual_insanity.config import load_settings

        data_dir = load_settings().resolved_data_dir()
    ident = result.workspace_id or result.run_id
    root = Path(data_dir) / "workspaces" / ident
    if root.is_dir():
        return root, "workspace_found"
    return None, "workspace_missing"


def public_workspace_ref(workspace_id: str | None, status: str) -> str | None:
    if status != "workspace_found" or not workspace_id:
        return None
    return f"workspaces/{workspace_id}"


def evaluation_status(
    *,
    grader: str,
    workspace_status: str,
    result: MissionResult,
    grade: dict[str, Any],
) -> str:
    if grader in ARTIFACT_GRADERS and workspace_status == "workspace_missing":
        return "workspace_missing"
    if grader in ARTIFACT_GRADERS and not result.artifacts:
        return "artifact_missing"
    if grade.get("artifact_correct") is False:
        return "artifact_incorrect"
    if workspace_status == "workspace_found":
        return "workspace_found"
    return "not_required"
