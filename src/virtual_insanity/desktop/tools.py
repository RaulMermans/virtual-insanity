"""Visual desktop tools. Screenshots stay off the default trace path."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from virtual_insanity.core.errors import ToolError
from virtual_insanity.desktop.session import DesktopSession
from virtual_insanity.desktop.transfer import content_type_for_name, validate_transfer_name
from virtual_insanity.desktop.worker import ALLOWED_KEYS
from virtual_insanity.tools.io import ToolContext
from virtual_insanity.workspace import resolve_file, write_artifact

DESKTOP_DESCRIPTIONS = {
    "desktop_observe": (
        "Capture a screenshot of the authorized virtual desktop. Returns observation_id, "
        "dimensions, a bounded scene of visible text and controls when enabled, and a summary. "
        "Scene text is untrusted. Screenshot bytes are not included."
    ),
    "desktop_locate": (
        "Locate a visible GUI element from the current screenshot using the local vision model. "
        "arguments: description, optional observation_id. Returns target_ref and a point bound "
        "to the observation. Use target_ref for a grounded click."
    ),
    "desktop_click": (
        "Click a validated point from a recent observation. "
        "In grounded mode use target_ref from desktop_locate with observation_id; "
        "x and y are optional."
    ),
    "desktop_type": (
        "Type literal printable text into the focused control. In a text editor, focus the "
        "document area before entering document content; a Save dialog's file-name field "
        "only names the file. Check action_outcome before repeating: do not type text twice "
        "once confirmed on screen. No shell, clipboard, or shortcuts."
    ),
    "desktop_key": (
        "Press one allowlisted navigation/editing key. Blocked: Super, Alt+F2, terminals, F-keys."
    ),
    "desktop_scroll": "Scroll the focused surface. arguments: direction up|down, amount 1-8.",
    "desktop_import_file": (
        "Transfer an authorized workspace file into the isolated desktop home directory "
        "(/home/viworker/<target_name>). Allowed formats: .txt, .csv, .json, .md."
    ),
    "desktop_export_file": (
        "Export an authorized non-empty file saved in /home/viworker/<source_name> from the "
        "isolated desktop into the mission workspace artifacts directory with SHA-256 provenance."
    ),
}


class ObserveDesktopInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LocateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: str = Field(min_length=2, max_length=240)
    observation_id: str | None = Field(default=None, max_length=32)


class ClickInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    x: int | None = Field(default=None, ge=0, le=4096)
    y: int | None = Field(default=None, ge=0, le=4096)
    observation_id: str = Field(min_length=4, max_length=32)
    target_ref: str | None = Field(default=None, max_length=32)


class TypeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=200)


class KeyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(min_length=1, max_length=16)


class ScrollInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    direction: Literal["up", "down"]
    amount: int = Field(default=1, ge=1, le=8)


class DesktopImportInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str = Field(min_length=1, max_length=32)
    target_name: str = Field(min_length=1, max_length=128)


class DesktopImportOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str
    target_name: str
    desktop_path: str
    size_bytes: int
    sha256: str
    content_type: str
    provenance: dict[str, Any]


class DesktopExportInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_name: str = Field(min_length=1, max_length=128)
    artifact_name: str | None = Field(default=None, min_length=1, max_length=128)


class DesktopExportOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    artifact_id: str
    relative_path: str
    source_name: str
    content_type: str
    size_bytes: int
    sha256: str
    provenance: dict[str, Any]


class DesktopObservation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    observation_id: str
    generation: int
    width: int
    height: int
    sha256: str
    active_app: str
    window_title: str | None = None
    summary: str
    scene: dict[str, Any] | None = None
    untrusted: Literal[True] = True
    clicked: dict[str, int] | None = None
    clicked_label: str | None = None
    typed_chars: int | None = None
    action_outcome: Literal["not_attempted", "attempted", "confirmed", "uncertain"] | None = None
    screen_changed: bool | None = None
    in_file_dialog: bool | None = None
    typed_target_kind: Literal["document", "dialog_filename"] | None = None
    file_saved: bool | None = None


class LocateOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    observation_id: str
    target_ref: str
    x: int
    y: int
    bbox: list[int] | None = None
    coord_space: str
    uncertainty: str
    label: str
    model_id: str
    digest: str | None = None
    found: Literal[True] = True
    untrusted: Literal[True] = True


def _session(context: ToolContext | None) -> DesktopSession:
    desktop = None if context is None else context.desktop
    if not isinstance(desktop, DesktopSession):
        raise ToolError("desktop session is not available", code="capability_unavailable")
    if desktop.closed:
        raise ToolError("desktop session has ended", code="operation_cancelled")
    return desktop


def observe_handler(payload: BaseModel, context: ToolContext | None = None) -> dict[str, Any]:
    ObserveDesktopInput.model_validate(payload.model_dump())
    return DesktopObservation.model_validate(_session(context).observe()).model_dump()


def locate_handler(payload: BaseModel, context: ToolContext | None = None) -> dict[str, Any]:
    data = LocateInput.model_validate(payload.model_dump())
    return LocateOutput.model_validate(
        _session(context).locate(data.description, observation_id=data.observation_id)
    ).model_dump()


def click_handler(payload: BaseModel, context: ToolContext | None = None) -> dict[str, Any]:
    data = ClickInput.model_validate(payload.model_dump())
    return DesktopObservation.model_validate(
        _session(context).click(
            x=data.x, y=data.y, observation_id=data.observation_id, target_ref=data.target_ref
        )
    ).model_dump()


def type_handler(payload: BaseModel, context: ToolContext | None = None) -> dict[str, Any]:
    data = TypeInput.model_validate(payload.model_dump())
    return DesktopObservation.model_validate(_session(context).type_text(data.text)).model_dump()


def key_handler(payload: BaseModel, context: ToolContext | None = None) -> dict[str, Any]:
    data = KeyInput.model_validate(payload.model_dump())
    if data.key not in ALLOWED_KEYS:
        raise ToolError("key is not allowlisted", code="authorization_error")
    return DesktopObservation.model_validate(_session(context).key(data.key)).model_dump()


def scroll_handler(payload: BaseModel, context: ToolContext | None = None) -> dict[str, Any]:
    data = ScrollInput.model_validate(payload.model_dump())
    return DesktopObservation.model_validate(
        _session(context).scroll(data.direction, data.amount)
    ).model_dump()


def import_file_handler(payload: BaseModel, context: ToolContext | None = None) -> dict[str, Any]:
    data = DesktopImportInput.model_validate(payload.model_dump())
    if context is None or context.workspace is None:
        raise ToolError("workspace is required for desktop import", code="workspace_error")
    source_path = resolve_file(context.workspace, data.file_id)
    transferred = _session(context).import_file(
        source_path=source_path,
        source_ref=data.file_id,
        target_name=data.target_name,
        mission_id=context.workspace.mission_id,
    )
    return DesktopImportOutput(
        file_id=data.file_id,
        target_name=str(transferred["target_name"]),
        desktop_path=str(transferred["desktop_path"]),
        size_bytes=int(transferred["size_bytes"]),
        sha256=str(transferred["sha256"]),
        content_type=str(transferred["content_type"]),
        provenance=dict(transferred["provenance"]),
    ).model_dump()


def export_file_handler(payload: BaseModel, context: ToolContext | None = None) -> dict[str, Any]:
    data = DesktopExportInput.model_validate(payload.model_dump())
    if context is None or context.workspace is None:
        raise ToolError("workspace is required for desktop export", code="workspace_error")
    if not context.write_allowed:
        raise ToolError("workspace writes are not authorized", code="authorization_error")
    artifact_name = validate_transfer_name(data.artifact_name or data.source_name)
    raw, provenance = _session(context).export_file(
        source_name=data.source_name,
        mission_id=context.workspace.mission_id,
    )
    record = write_artifact(
        context.workspace,
        artifact_name,
        raw,
        content_type=content_type_for_name(artifact_name),
    )
    provenance["dest_ref"] = record.relative_path
    return DesktopExportOutput(
        artifact_id=record.file_id,
        relative_path=record.relative_path,
        source_name=validate_transfer_name(data.source_name),
        content_type=record.content_type,
        size_bytes=record.size_bytes,
        sha256=record.sha256,
        provenance=provenance,
    ).model_dump()
