"""External telemetry restrictions applied at every runtime entry point."""

from __future__ import annotations

import os


def apply_external_telemetry_restrictions() -> None:
    """Force LangSmith/LangChain tracing off and drop tracing API keys.

    Also enables LangGraph's strict msgpack allowlist (defense in depth;
    this runtime does not persist checkpoints in Sprint 1).
    """

    os.environ["LANGCHAIN_TRACING_V2"] = "false"
    os.environ["LANGSMITH_TRACING"] = "false"
    os.environ["LANGCHAIN_TRACING"] = "false"
    os.environ["LANGSMITH_TRACING_V2"] = "false"
    os.environ["LANGGRAPH_STRICT_MSGPACK"] = "true"
    os.environ.pop("LANGCHAIN_API_KEY", None)
    os.environ.pop("LANGSMITH_API_KEY", None)
