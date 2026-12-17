"""Bounded, allowlisted artifact transfer between workspace and isolated desktop."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from virtual_insanity.core.errors import ToolError

ALLOWED_TRANSFER_ROOT = "/home/viworker"
ALLOWED_TRANSFER_EXTENSIONS = frozenset({".txt", ".csv", ".json", ".md"})
MAX_TRANSFER_BYTES = 1_048_576
SAFE_TRANSFER_FILENAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")

CONTENT_TYPES = {
    ".txt": "text/plain",
    ".csv": "text/csv",
    ".json": "application/json",
    ".md": "text/markdown",
}


class TransferProvenance(BaseModel):
    """Auditable metadata for a single authorized desktop file transfer."""

    model_config = ConfigDict(extra="forbid")

    direction: Literal["import", "export"]
    mission_id: str = Field(min_length=1, max_length=64)
    source_ref: str = Field(min_length=1, max_length=256)
    dest_ref: str = Field(min_length=1, max_length=256)
    size_bytes: int = Field(ge=1, le=MAX_TRANSFER_BYTES)
    sha256: str = Field(min_length=64, max_length=64)
    content_type: str = Field(min_length=1, max_length=64)


def validate_transfer_name(name: str) -> str:
    cleaned = name.strip()
    if (
        not cleaned
        or "\x00" in cleaned
        or "/" in cleaned
        or "\\" in cleaned
        or ".." in cleaned
        or cleaned.startswith(".")
    ):
        raise ToolError(
            "transfer filename must be a simple basename without path separators or traversal",
            code="workspace_path_rejected",
        )
    if not SAFE_TRANSFER_FILENAME.fullmatch(cleaned):
        raise ToolError(
            "transfer filename contains disallowed characters",
            code="workspace_path_rejected",
        )
    suffix = Path(cleaned).suffix.lower()
    if suffix not in ALLOWED_TRANSFER_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_TRANSFER_EXTENSIONS))
        raise ToolError(
            f"transfer file extension {suffix!r} is not allowlisted (allowed: {allowed})",
            code="workspace_path_rejected",
        )
    return cleaned


def validate_transfer_bytes(data: bytes, *, max_bytes: int = MAX_TRANSFER_BYTES) -> str:
    if not data:
        raise ToolError(
            "transferred artifact is empty; non-empty content is required",
            code="empty_artifact",
        )
    if len(data) > max_bytes:
        raise ToolError(
            f"transferred artifact exceeds size limit ({len(data)} > {max_bytes} bytes)",
            code="workspace_limit",
        )
    return hashlib.sha256(data).hexdigest()


def content_type_for_name(name: str) -> str:
    return CONTENT_TYPES.get(Path(name).suffix.lower(), "text/plain")
