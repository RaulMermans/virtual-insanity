"""Process-isolated tool execution. Timed-out workers cannot commit artifacts."""

from __future__ import annotations

import multiprocessing
from typing import Any

from virtual_insanity.core.errors import ToolError, WorkspaceError
from virtual_insanity.tools.io import ArtifactWriteInput, ToolContext
from virtual_insanity.workspace import (
    Workspace,
    close_workspace,
    workspace_from_snapshot,
    write_artifact,
)


def _worker(
    queue: multiprocessing.Queue[tuple[str, object]],
    tool_id: str,
    arguments: dict[str, Any],
    snapshot: dict[str, Any] | None,
    write_allowed: bool,
) -> None:
    try:
        from virtual_insanity.tools.registry import get_registry

        spec = get_registry()[tool_id]
        payload = spec.input_schema.model_validate(arguments)
        if tool_id == "artifact_write":
            data = ArtifactWriteInput.model_validate(payload.model_dump())
            queue.put(
                (
                    "ok",
                    {
                        "relative_path": data.relative_path,
                        "content": data.content,
                        "content_type": data.content_type,
                    },
                )
            )
            return
        context = None
        if snapshot is not None:
            workspace = workspace_from_snapshot(snapshot)
            context = ToolContext(workspace, write_allowed=write_allowed)
        result = spec.handler(payload, context) if spec.needs_workspace else spec.handler(payload)
        queue.put(("ok", result))
    except Exception as exc:
        code = getattr(exc, "code", "tool_error")
        queue.put(("err", {"message": str(exc), "code": str(code)}))


def run_isolated(
    tool_id: str,
    arguments: dict[str, Any],
    *,
    timeout_seconds: float,
    workspace: Workspace | None,
    write_allowed: bool,
) -> dict[str, Any]:
    ctx = multiprocessing.get_context("fork")
    queue: multiprocessing.Queue[tuple[str, object]] = ctx.Queue()
    snapshot = None if workspace is None else workspace.snapshot()
    proc = ctx.Process(
        target=_worker,
        args=(queue, tool_id, arguments, snapshot, write_allowed),
        name=f"vi-tool-{tool_id}",
    )
    proc.start()
    proc.join(timeout_seconds)
    if proc.is_alive():
        proc.kill()
        proc.join(1.0)
        raise ToolError("tool timed out", code="tool_timeout", recoverable=True)
    if proc.exitcode not in {0, None}:
        raise ToolError("tool worker crashed", code="tool_error")
    if queue.empty():
        raise ToolError("tool worker produced no result", code="tool_error")
    status, payload = queue.get()
    if status == "err":
        detail = (
            payload
            if isinstance(payload, dict)
            else {"message": str(payload), "code": "tool_error"}
        )
        raise ToolError(str(detail.get("message")), code=str(detail.get("code") or "tool_error"))
    if not isinstance(payload, dict):
        raise ToolError("tool produced invalid output", code="tool_invalid_output")
    if tool_id == "artifact_write":
        if workspace is None:
            raise ToolError("workspace is required", code="workspace_error")
        if not write_allowed:
            raise ToolError("workspace writes are not authorized", code="authorization_error")
        if workspace.closed:
            raise ToolError("mission has terminated", code="operation_cancelled")
        try:
            record = write_artifact(
                workspace,
                str(payload["relative_path"]),
                str(payload["content"]).encode("utf-8"),
                content_type=str(payload.get("content_type") or "text/plain"),
            )
        except WorkspaceError as exc:
            raise ToolError(str(exc), code=exc.code) from exc
        return {
            "artifact_id": record.file_id,
            "relative_path": record.relative_path,
            "content_type": record.content_type,
            "size_bytes": record.size_bytes,
            "sha256": record.sha256,
        }
    return payload


def reject_if_closed(workspace: Workspace | None) -> None:
    if workspace is not None and workspace.closed:
        raise ToolError("mission has terminated", code="operation_cancelled")


def terminate_workspace(workspace: Workspace | None) -> None:
    if workspace is not None:
        close_workspace(workspace)
