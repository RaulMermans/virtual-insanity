from __future__ import annotations

import time

import pytest
from pydantic import BaseModel, ConfigDict

from virtual_insanity.core.contracts import ExecutionMode, PermissionClass
from virtual_insanity.core.errors import ToolError
from virtual_insanity.tools.registry import ToolSpec, execute_tool


class _Empty(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _sleep(_payload: BaseModel) -> dict[str, object]:
    time.sleep(5)
    return {}


def test_tool_timeout_does_not_wait_for_shutdown() -> None:
    spec = ToolSpec(
        tool_id="calculator",
        description="slow",
        permission=PermissionClass.READ_ONLY,
        modality=ExecutionMode.PROGRAMMATIC,
        timeout_seconds=0.05,
        input_schema=_Empty,
        output_schema=_Empty,
        handler=_sleep,
    )
    started = time.monotonic()
    with pytest.raises(ToolError, match="timed out"):
        execute_tool(spec, {}, timeout_seconds=0.05)
    elapsed = time.monotonic() - started
    assert elapsed < 1.0
