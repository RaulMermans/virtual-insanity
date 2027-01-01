"""Per-mission isolated X11 session. Models never receive docker or shell access."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

from virtual_insanity.core.errors import ToolError, UnsupportedExecutionError
from virtual_insanity.desktop.grounding import (
    GROUNDING_JSON_SCHEMA,
    SCENE_JSON_SCHEMA,
    GroundingBox,
    MappedPoint,
    grounding_prompt,
    grounding_repair_prompt,
    map_grounding,
    parse_grounding_text,
    parse_scene_text,
    scene_prompt,
)
from virtual_insanity.desktop.transfer import (
    ALLOWED_TRANSFER_ROOT,
    MAX_TRANSFER_BYTES,
    TransferProvenance,
    content_type_for_name,
    validate_transfer_bytes,
    validate_transfer_name,
)
from virtual_insanity.desktop.worker import (
    DOCKERFILE_DIR,
    IMAGE_NAME,
    SCREEN_HEIGHT,
    SCREEN_WIDTH,
    click_argv,
    docker_run_args,
    isolation_violations,
    key_argv,
    screenshot_argv,
    scroll_argv,
    type_argv,
    validate_apps,
    validate_mission,
)
from virtual_insanity.models.ollama import ollama_json

_PROBE: dict[str, Any] | None = None
MAX_SCREENSHOT_BYTES = 2_000_000


def _run(
    argv: list[str], *, timeout: float, stdin_bytes: bytes | None = None
) -> subprocess.CompletedProcess[bytes]:
    try:
        return subprocess.run(
            argv,
            check=False,
            input=stdin_bytes,
            capture_output=True,
            timeout=timeout,
        )
    except FileNotFoundError as exc:
        raise UnsupportedExecutionError(
            "docker is not installed", code="capability_unavailable"
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise ToolError("desktop worker timed out", code="tool_timeout") from exc


class DesktopSession:
    def __init__(self) -> None:
        self.container: str | None = None
        self.session_id = uuid.uuid4().hex[:16]
        self.generation = 0
        self.screen_width = SCREEN_WIDTH
        self.screen_height = SCREEN_HEIGHT
        self.observations: dict[str, dict[str, Any]] = {}
        self.current_observation_id: str | None = None
        self.closed = False
        self.record_dir: Path | None = None
        self.staging_dir: Path | None = None
        self.active_app = "fixture"
        self.apps: tuple[str, ...] = ("fixture",)
        self.vision_model: str | None = None
        self.vision_digest: str | None = None
        self.last_grounding_text: str | None = None
        self.deadline: float | None = None
        self.scene_enabled = os.environ.get("VI_DESKTOP_SCENE", "0").lower() in {"1", "true", "yes"}
        self.grounded_clicks = os.environ.get("VI_DESKTOP_GROUNDED_CLICKS", "0").lower() in {
            "1",
            "true",
            "yes",
        }
        self.groundings: dict[str, dict[str, Any]] = {}
        self.vision_usage: list[dict[str, Any]] = []
        self.diagnostics_enabled = os.environ.get("VI_VISUAL_DIAGNOSTICS", "0").lower() in {
            "1",
            "true",
            "yes",
        }
        self._pending_click: tuple[int, int] | None = None
        self.action_history: list[dict[str, Any]] = []
        self._typed_records: list[dict[str, Any]] = []
        self._last_mutating_action: str | None = None
        self._last_document_scene: dict[str, Any] | None = None
        self._confirmed_doc_observation_id: str | None = None
        self.file_saved_via_dialog: bool = False
        self.require_nonempty_document: bool = False
        self.transfers: list[dict[str, Any]] = []

    def configure_mission_guard(
        self,
        *,
        objective: str | None = None,
        require_nonempty_document: bool | None = None,
    ) -> None:
        """Configure objective-sensitive empty-document save protection.

        Never globally prohibits empty-file creation: only activates when
        explicitly requested or when the mission objective requests writing
        nonempty document content without asking for an empty/blank file.
        """
        if require_nonempty_document is not None:
            self.require_nonempty_document = bool(require_nonempty_document)
            return
        if not objective:
            self.require_nonempty_document = False
            return
        lowered = objective.casefold()
        if any(
            phrase in lowered
            for phrase in ("empty file", "blank file", "empty document", "blank document")
        ):
            self.require_nonempty_document = False
            return
        has_content_verb = any(
            token in lowered for token in ("type ", "write ", "enter ", "containing", "report")
        )
        has_save_intent = any(token in lowered for token in ("save", "editor", "document"))
        self.require_nonempty_document = bool(has_content_verb and has_save_intent)

    def start(
        self,
        *,
        apps: list[str],
        mission: str,
        layout_seed: int,
        timeout_seconds: float,
        record_dir: Path | None = None,
        staging_dir: Path | None = None,
    ) -> dict[str, Any]:
        if self.closed:
            raise ToolError("desktop session is closed", code="operation_cancelled")
        self.apps = validate_apps(apps)
        self.deadline = time.monotonic() + timeout_seconds
        mission_id = validate_mission(mission)
        self.active_app = self.apps[0]
        self.record_dir = record_dir
        self.staging_dir = staging_dir or Path(tempfile.mkdtemp(prefix="vi-desk-"))
        if record_dir is not None:
            record_dir.mkdir(parents=True, exist_ok=True)
        self.staging_dir.mkdir(parents=True, exist_ok=True)
        name = f"vi-desk-{self.session_id}"
        args = docker_run_args(
            name=name, apps=self.apps, mission=mission_id, layout_seed=layout_seed
        )
        problems = isolation_violations(args)
        if problems:
            raise UnsupportedExecutionError(
                f"desktop isolation rejected: {problems}",
                code="capability_unavailable",
            )
        created = _run(args, timeout=min(30.0, max(0.01, self.deadline - time.monotonic())))
        if created.returncode != 0:
            detail = created.stderr.decode("utf-8", errors="replace")[:200]
            raise UnsupportedExecutionError(
                f"desktop worker failed to start: {detail}",
                code="capability_unavailable",
            )
        self.container = name
        deadline = min(self.deadline, time.monotonic() + 45.0)
        last_error = "desktop session was not ready"
        observation: dict[str, Any] | None = None
        while time.monotonic() < deadline:
            try:
                observation = self.observe(interpret_scene=False)
                title = self._exec(["xdotool", "getactivewindow", "getwindowname"], timeout=5.0)
                visible_name = title.stdout.decode("utf-8", errors="replace").lower()
                expected_title = {
                    "fixture": "VI Desktop Fixture",
                    "editor": "VI Editor",
                    "galculator": "Galculator",
                    "mousepad": "Mousepad",
                }[self.active_app]
                focused = title.returncode == 0 and expected_title.lower() in visible_name
                if self.active_app in {"fixture", "editor"}:
                    ready = (
                        self._exec(["cat", "/tmp/vi-desktop-state.json"], timeout=5.0).returncode
                        == 0
                    )
                else:
                    ready = True
                if ready and not focused:
                    candidates = self._exec(
                        ["xdotool", "search", "--name", expected_title], timeout=5.0
                    )
                    first = candidates.stdout.decode("ascii", errors="ignore").splitlines()[:1]
                    if candidates.returncode == 0 and first and first[0].isdigit():
                        self._exec(["xdotool", "windowactivate", first[0]], timeout=5.0)
                if observation.get("width") == SCREEN_WIDTH and ready and focused:
                    time.sleep(min(0.2, max(0.0, deadline - time.monotonic())))
                    return self.observe()
                last_error = (
                    f"expected visible {self.active_app} window; "
                    f"observed {visible_name[:80]!r}, state_ready={ready}"
                )
            except ToolError as exc:
                last_error = str(exc)
            time.sleep(0.4)
        self.close()
        raise UnsupportedExecutionError(last_error, code="capability_unavailable")

    def _exec(
        self,
        inner: list[str],
        *,
        timeout: float = 8.0,
        respect_deadline: bool = True,
        stdin_bytes: bytes | None = None,
    ) -> subprocess.CompletedProcess[bytes]:
        if self.closed or not self.container:
            raise ToolError("desktop session is not running", code="operation_cancelled")
        if respect_deadline and self.deadline is not None:
            remaining = self.deadline - time.monotonic()
            if remaining <= 0:
                raise ToolError("desktop mission deadline exceeded", code="tool_timeout")
            timeout = min(timeout, remaining)
        inner_timeout = max(0.1, timeout - 0.5)
        argv = [
            "docker",
            "exec",
            *(["-i"] if stdin_bytes is not None else []),
            "-u",
            "1000:1000",
            "-e",
            "DISPLAY=:99",
            "-e",
            "HOME=/home/viworker",
            self.container,
            "timeout",
            "--signal=KILL",
            f"{inner_timeout:.3f}s",
            *inner,
        ]
        result = _run(argv, timeout=timeout, stdin_bytes=stdin_bytes)
        if result.returncode == 124:
            raise ToolError("desktop worker operation timed out", code="tool_timeout")
        return result

    def observe(self, *, interpret_scene: bool = True) -> dict[str, Any]:
        click_point = self._pending_click
        self._pending_click = None
        shot = self._exec(screenshot_argv(), timeout=8.0)
        if shot.returncode != 0:
            raise ToolError("screenshot failed", code="tool_error")
        pulled = self._exec(["cat", "/tmp/vi-obs.png"], timeout=8.0)
        if pulled.returncode != 0 or not pulled.stdout:
            raise ToolError("screenshot copy failed", code="tool_error")
        blob = pulled.stdout
        if len(blob) > MAX_SCREENSHOT_BYTES or blob[:8] != b"\x89PNG\r\n\x1a\n":
            raise ToolError("screenshot is not a valid bounded PNG", code="tool_error")
        try:
            from PIL import Image
        except ImportError as exc:
            raise ToolError(
                "pillow is required to validate screenshots", code="tool_error"
            ) from exc
        image = Image.open(io.BytesIO(blob))
        image.load()
        width, height = image.size
        if width < 64 or height < 64:
            raise ToolError("screenshot dimensions are implausible", code="tool_error")
        self.screen_width, self.screen_height = width, height
        digest = hashlib.sha256(blob).hexdigest()
        self.generation += 1
        observation_id = f"obs-{self.generation:04d}"
        window_title: str | None = None
        if self.container:
            title_res = self._exec(["xdotool", "getactivewindow", "getwindowname"], timeout=3.0)
            if title_res.returncode == 0:
                raw_title = title_res.stdout.decode("utf-8", errors="replace").strip()
                if raw_title:
                    window_title = raw_title[:128]
        record = {
            "observation_id": observation_id,
            "generation": self.generation,
            "width": width,
            "height": height,
            "sha256": digest,
            "active_app": self.active_app,
            "window_title": window_title,
            "bytes": blob,
        }
        self.observations[observation_id] = record
        self.current_observation_id = observation_id
        self.groundings.clear()
        if len(self.observations) > 2:
            self.observations.pop(next(iter(self.observations)))
        if self.record_dir is not None:
            (self.record_dir / f"{observation_id}.png").write_bytes(blob)
        summary = f"{width}x{height} desktop observation {observation_id}; app={self.active_app}"
        scene = None
        if self.scene_enabled and interpret_scene:
            previous = next(
                (
                    item
                    for item in self.observations.values()
                    if item is not record
                    and "scene" in item
                    and (
                        item["sha256"] == digest
                        or self._same_clickable_screen(
                            item["bytes"], blob, click_point or (-100, -100)
                        )
                    )
                ),
                None,
            )
            if previous is not None:
                scene = {**previous["scene"], "observation_id": observation_id}
            else:
                scene = self._interpret_scene(record)
            record["scene"] = scene
            summary = (
                f"visible app={scene.get('application') or 'unknown'}; "
                f"dialog={scene.get('dialog') or 'none'}; "
                f"controls={len(scene.get('controls') or [])}"
            )
        in_dialog = self._is_save_or_file_dialog(scene, window_title=window_title)
        modal_title = self._modal_dialog_title(window_title)
        if isinstance(scene, dict) and not scene.get("dialog") and (in_dialog or modal_title):
            scene = {**scene, "dialog": modal_title or window_title or "File Dialog"}
            record["scene"] = scene
            summary = (
                f"visible app={scene.get('application') or 'unknown'}; "
                f"dialog={scene.get('dialog') or 'none'}; "
                f"controls={len(scene.get('controls') or [])}"
            )
        if self.active_app in {"editor", "mousepad"} and not in_dialog:
            self._last_document_scene = scene if isinstance(scene, dict) else None
            summary = f"{summary}; document canvas ready for click/type before Save As"
        elif in_dialog and self._has_observed_document_content():
            summary = (
                f"{summary}; file dialog open with document already typed; "
                "click Save or press Return to confirm filename"
            )
        elif (
            in_dialog
            and self.require_nonempty_document
            and not self._has_observed_document_content()
        ):
            summary = (
                f"{summary}; file dialog open while document is empty; "
                "press Escape or click Cancel, type document content first, then save"
            )
        return {
            "observation_id": observation_id,
            "generation": self.generation,
            "width": width,
            "height": height,
            "sha256": digest,
            "active_app": self.active_app,
            "window_title": window_title,
            "summary": summary,
            "scene": scene,
            "in_file_dialog": in_dialog,
            "untrusted": True,
        }

    @staticmethod
    def _same_clickable_screen(before: bytes, after: bytes, point: tuple[int, int]) -> bool:
        """Ignore a blinking caret, but reject meaningful changes before a grounded click."""
        from PIL import Image, ImageChops

        old = Image.open(io.BytesIO(before)).convert("RGB")
        new = Image.open(io.BytesIO(after)).convert("RGB")
        if old.size != new.size:
            return False
        bounds = ImageChops.difference(old, new).getbbox()
        if bounds is None:
            return True
        left, top, right, bottom = bounds
        width, height = right - left, bottom - top
        x, y = point
        caret_shape = (width <= 4 and height <= 32) or (height <= 4 and width <= 32)
        away_from_target = not (left - 8 <= x < right + 8 and top - 8 <= y < bottom + 8)
        return caret_shape and away_from_target

    def _interpret_scene(self, record: dict[str, Any]) -> dict[str, Any]:
        from virtual_insanity.tools.local_inference import INFERENCE_LOCK
        from virtual_insanity.tools.vision import vision_status

        status = vision_status()
        model_id = status.get("model_id")
        if not status.get("ready") or not isinstance(model_id, str):
            raise ToolError(
                "vision model is unavailable for scene interpretation",
                code="capability_unavailable",
            )
        self.vision_model = model_id
        self.vision_digest = str(status.get("digest")) if status.get("digest") else None
        remaining = (self.deadline or time.monotonic() + 120.0) - time.monotonic()
        if remaining <= 0:
            raise ToolError("desktop mission deadline exceeded", code="tool_timeout")
        with INFERENCE_LOCK:
            payload = ollama_json(
                "/api/generate",
                {
                    "model": model_id,
                    "prompt": scene_prompt(width=record["width"], height=record["height"]),
                    "images": [base64.b64encode(record["bytes"]).decode("ascii")],
                    "format": SCENE_JSON_SCHEMA,
                    "stream": False,
                    "options": {"temperature": 0, "num_predict": 450},
                },
                timeout=min(120.0, remaining),
            )
        response_text = str(payload.get("response") or "")
        usage = {
            "kind": "scene",
            "observation_id": record["observation_id"],
            "prompt_tokens": payload.get("prompt_eval_count"),
            "completion_tokens": payload.get("eval_count"),
        }
        if self.diagnostics_enabled:
            usage["raw_response"] = response_text[:2000]
        self.vision_usage.append(usage)
        return parse_scene_text(response_text, record["observation_id"])

    def locate(self, description: str, *, observation_id: str | None = None) -> dict[str, Any]:
        target_id = observation_id or self.current_observation_id
        if target_id is None or target_id not in self.observations:
            raise ToolError("locate requires a current screenshot", code="stale_element")
        if target_id != self.current_observation_id:
            raise ToolError("element reference is stale", code="stale_element")
        record = self.observations[target_id]
        scene = record.get("scene")
        if self.scene_enabled and isinstance(scene, dict) and scene.get("dialog"):
            controls = scene.get("controls")
            labels = (
                [
                    str(item.get("label") or "").casefold()
                    for item in controls
                    if isinstance(item, dict) and item.get("label")
                ]
                if isinstance(controls, list)
                else []
            )
            if not any(label in description.casefold() for label in labels):
                raise ToolError(
                    "target is not among the visible dialog controls; handle the dialog first",
                    code="element_not_found",
                )
        from virtual_insanity.tools.local_inference import INFERENCE_LOCK
        from virtual_insanity.tools.vision import vision_status

        status = vision_status()
        model_id = status.get("model_id")
        if not status.get("ready") or not isinstance(model_id, str):
            raise ToolError(
                str(status.get("reason") or "vision model is unavailable"),
                code="capability_unavailable",
            )
        self.vision_model = model_id
        digest = status.get("digest")
        self.vision_digest = str(digest) if isinstance(digest, str) else None
        encoded = base64.b64encode(record["bytes"]).decode("ascii")
        prompts = [
            grounding_prompt(
                description[:240], width=int(record["width"]), height=int(record["height"])
            ),
            grounding_repair_prompt(
                description[:240], width=int(record["width"]), height=int(record["height"])
            ),
        ]
        box: GroundingBox | None = None
        last_exc: ToolError | None = None
        for attempt_idx, prompt in enumerate(prompts):
            remaining = (self.deadline or time.monotonic() + 120.0) - time.monotonic()
            if remaining <= 0:
                raise ToolError("desktop mission deadline exceeded", code="tool_timeout")
            with INFERENCE_LOCK:
                payload = ollama_json(
                    "/api/generate",
                    {
                        "model": model_id,
                        "prompt": prompt,
                        "images": [encoded],
                        "format": GROUNDING_JSON_SCHEMA,
                        "stream": False,
                        "options": {"temperature": 0, "num_predict": 160},
                    },
                    timeout=min(120.0, remaining),
                )
            text = str(payload.get("response") or "")
            self.last_grounding_text = text[:500]
            usage = {
                "kind": "locate" if attempt_idx == 0 else "locate_retry",
                "observation_id": target_id,
                "prompt_tokens": payload.get("prompt_eval_count"),
                "completion_tokens": payload.get("eval_count"),
            }
            if self.diagnostics_enabled:
                usage["raw_response"] = text[:500]
            self.vision_usage.append(usage)
            try:
                candidate = parse_grounding_text(text)
                if candidate.found and self.grounded_clicks and candidate.coord_space is None:
                    raise ToolError(
                        "grounding omitted coordinate convention", code="invalid_coordinates"
                    )
                box = candidate
                break
            except ToolError as exc:
                last_exc = exc
                if attempt_idx == 0 and exc.code in {"invalid_coordinates", "element_not_found"}:
                    continue
                raise
        if box is None:
            raise last_exc or ToolError(
                "element was not located reliably", code="element_not_found"
            )
        mapped = map_grounding(
            box,
            screen_w=int(record["width"]),
            screen_h=int(record["height"]),
        )
        ref = f"target-{self.generation:04d}-{len(self.groundings) + 1:02d}"
        resolved_label = mapped.label or description[:64]
        self.groundings[ref] = {
            "observation_id": target_id,
            "sha256": record["sha256"],
            "x": mapped.x,
            "y": mapped.y,
            "label": resolved_label,
        }
        return {
            "observation_id": target_id,
            "target_ref": ref,
            "x": mapped.x,
            "y": mapped.y,
            "bbox": list(mapped.bbox) if mapped.bbox else None,
            "coord_space": mapped.coord_space,
            "uncertainty": mapped.uncertainty,
            "label": resolved_label,
            "model_id": model_id,
            "digest": self.vision_digest,
            "found": True,
            "untrusted": True,
        }

    def _require_point(
        self, *, x: int | None, y: int | None, observation_id: str | None
    ) -> tuple[int, int, str]:
        obs_id = observation_id or self.current_observation_id
        if (
            obs_id is None
            or obs_id != self.current_observation_id
            or obs_id not in self.observations
        ):
            raise ToolError("graphical action used a stale observation", code="stale_element")
        record = self.observations[obs_id]
        if x is None or y is None:
            raise ToolError("click requires coordinates", code="invalid_coordinates")
        if x < 0 or y < 0 or x >= int(record["width"]) or y >= int(record["height"]):
            raise ToolError("click is out of bounds", code="invalid_coordinates")
        return x, y, obs_id

    def _settle(self) -> None:
        remaining = (self.deadline or time.monotonic() + 1.0) - time.monotonic()
        if remaining <= 0:
            raise ToolError("desktop mission deadline exceeded", code="tool_timeout")
        time.sleep(min(0.15, remaining))

    def _modal_dialog_title(self, window_title: str | None) -> str | None:
        if not window_title:
            return None
        lowered = window_title.casefold()
        main_titles = {
            "fixture": "vi desktop fixture",
            "editor": "vi editor",
            "galculator": "galculator",
            "mousepad": "mousepad",
        }
        expected = main_titles.get(self.active_app, "")
        if expected and expected in lowered:
            return None
        return window_title

    @staticmethod
    def _is_save_or_file_dialog(scene: object, *, window_title: str | None = None) -> bool:
        if isinstance(window_title, str) and any(
            token in window_title.casefold()
            for token in ("save as", "save file", "open file", "choose file", "select file")
        ):
            return True
        if not isinstance(scene, dict):
            return False
        dialog = scene.get("dialog")
        if isinstance(dialog, str) and any(
            token in dialog.casefold() for token in ("save", "open", "file", "choose")
        ):
            return True
        controls = scene.get("controls")
        if isinstance(controls, list):
            for ctrl in controls:
                if not isinstance(ctrl, dict):
                    continue
                role = str(ctrl.get("role") or "").casefold()
                label = str(ctrl.get("label") or "").casefold()
                if role == "dialog_filename_input":
                    return True
                if role == "dialog" and any(
                    token in label for token in ("save", "open", "file", "choose")
                ):
                    return True
        vtext = scene.get("visible_text")
        if isinstance(vtext, list):
            joined = " ".join(str(item).casefold() for item in vtext if isinstance(item, str))
            if any(
                marker in joined
                for marker in ("file name:", "files of type:", "directory: /home/viworker")
            ):
                return True
        return False

    @staticmethod
    def _looks_like_filename(text: str) -> bool:
        return bool(re.fullmatch(r"[A-Za-z0-9._-]+\.(?:txt|csv|json|md)", text.strip()))

    @staticmethod
    def _text_visible_in_scene(text: str, scene: object) -> bool:
        if not isinstance(scene, dict):
            return False
        needle = text.strip().casefold()
        if not needle:
            return False
        haystacks: list[str] = []
        for key in ("visible_text", "values"):
            items = scene.get(key)
            if isinstance(items, list):
                haystacks.extend(str(item) for item in items if isinstance(item, str))
        controls = scene.get("controls")
        if isinstance(controls, list):
            for ctrl in controls:
                if isinstance(ctrl, dict) and isinstance(ctrl.get("visible_value"), str):
                    haystacks.append(ctrl["visible_value"])
        return any(needle in entry.casefold() for entry in haystacks)

    @staticmethod
    def _is_save_confirm_label(label: str | None) -> bool:
        if not label:
            return False
        norm = label.strip().casefold()
        if any(token in norm for token in ("cancel", "close", "dismiss", "abort", "no")):
            return False
        return norm in {"save", "ok", "confirm", "yes"} or norm.startswith("save ")

    def _has_observed_document_content(self) -> bool:
        """Verify nonempty document content from observed state, not typing history alone."""
        confirmed_doc_records = [
            record
            for record in self._typed_records
            if record.get("target_kind") == "document" and record.get("outcome") == "confirmed"
        ]
        if not confirmed_doc_records:
            return False
        if self._confirmed_doc_observation_id is not None:
            return True
        if self._last_document_scene is not None:
            for record in confirmed_doc_records:
                text = str(record.get("text") or "")
                if text and self._text_visible_in_scene(text, self._last_document_scene):
                    return True
            return False
        return True

    def click(
        self,
        *,
        x: int | None,
        y: int | None,
        observation_id: str | None,
        target_ref: str | None = None,
    ) -> dict[str, Any]:
        clicked_label: str | None = None
        if self.grounded_clicks:
            target = self.groundings.get(target_ref or "")
            if target is None or target["observation_id"] != observation_id:
                raise ToolError(
                    "click requires a current grounding reference", code="stale_element"
                )
            if (x is not None and x != target["x"]) or (y is not None and y != target["y"]):
                raise ToolError(
                    "click coordinates disagree with grounding", code="invalid_coordinates"
                )
            x, y = target["x"], target["y"]
            clicked_label = str(target.get("label")) if target.get("label") else None
            shot = self._exec(screenshot_argv(), timeout=8.0)
            captured = self._exec(["cat", "/tmp/vi-obs.png"], timeout=8.0)
            if (
                shot.returncode != 0
                or captured.returncode != 0
                or (
                    hashlib.sha256(captured.stdout).hexdigest() != target["sha256"]
                    and not self._same_clickable_screen(
                        self.observations[observation_id or ""]["bytes"],
                        captured.stdout,
                        (x, y),
                    )
                )
            ):
                raise ToolError("screen changed since grounding", code="stale_element")
        elif target_ref and x is None and y is None:
            target = self.groundings.get(target_ref)
            if target is None or target["observation_id"] != observation_id:
                raise ToolError("unknown or stale target_ref", code="stale_element")
            x, y = target["x"], target["y"]
        px, py, obs_id = self._require_point(x=x, y=y, observation_id=observation_id)
        current_obs = self.observations.get(obs_id) or {}
        before_sha = current_obs["sha256"]
        in_file_dialog = self._is_save_or_file_dialog(
            current_obs.get("scene"), window_title=current_obs.get("window_title")
        )
        if (
            in_file_dialog
            and self.active_app in {"editor", "mousepad"}
            and self.require_nonempty_document
            and self._is_save_confirm_label(clicked_label)
            and not self._has_observed_document_content()
        ):
            self.action_history.append(
                {
                    "action": "click",
                    "label": clicked_label,
                    "outcome": "not_attempted",
                    "reason": "empty_document_save_blocked",
                    "screen_changed": False,
                }
            )
            raise ToolError(
                "Cannot save an empty document: the mission requires nonempty document content, "
                "but the observed editor document is currently empty. Dismiss the Save dialog "
                "(press Escape or click Cancel), click the document editing canvas, type the "
                "required content, verify it appears on screen, and then save.",
                code="empty_document_save_blocked",
            )
        if (
            clicked_label
            and self.action_history
            and self.action_history[-1].get("action") == "click"
            and self.action_history[-1].get("label") == clicked_label
            and self.action_history[-1].get("outcome") == "attempted"
            and self.action_history[-1].get("screen_changed") is False
            and self.action_history[-1].get("before_sha") == before_sha
        ):
            self.action_history.append(
                {
                    "action": "click",
                    "label": clicked_label,
                    "outcome": "not_attempted",
                    "reason": "duplicate_desktop_action",
                    "screen_changed": False,
                }
            )
            raise ToolError(
                f"Button {clicked_label!r} was already clicked on this unchanged screen; "
                "do not click it again. Proceed to the next required step or tool.",
                code="duplicate_desktop_action",
            )
        result = self._exec(click_argv(px, py))
        if result.returncode != 0:
            self.action_history.append(
                {
                    "action": "click",
                    "label": clicked_label,
                    "outcome": "attempted",
                    "screen_changed": False,
                }
            )
            raise ToolError("click failed", code="tool_error")
        self._settle()
        self._pending_click = (px, py)
        observation = self.observe()
        screen_changed = observation["sha256"] != before_sha
        if screen_changed:
            outcome = "confirmed"
        elif clicked_label:
            outcome = "attempted"
        else:
            outcome = "uncertain"
        observation["clicked"] = {"x": px, "y": py}
        observation["clicked_label"] = clicked_label
        observation["action_outcome"] = outcome
        observation["screen_changed"] = screen_changed
        if (
            in_file_dialog
            and self._is_save_confirm_label(clicked_label)
            and not observation.get("in_file_dialog")
            and screen_changed
        ):
            self.file_saved_via_dialog = True
            observation["file_saved"] = True
            observation["summary"] = (
                f"{observation.get('summary') or ''}; file saved successfully; "
                "proceed to desktop_export_file (if requested) or finish"
            )
        if clicked_label and any(
            token in clicked_label.casefold() for token in ("new", "clear", "discard")
        ):
            self._confirmed_doc_observation_id = None
        self._last_mutating_action = "click"
        self.action_history.append(
            {
                "action": "click",
                "label": clicked_label,
                "outcome": outcome,
                "screen_changed": screen_changed,
                "before_sha": before_sha,
                "observation_id": observation["observation_id"],
            }
        )
        return observation

    def type_text(self, text: str) -> dict[str, Any]:
        current = (
            self.observations.get(self.current_observation_id)
            if self.current_observation_id
            else None
        )
        before_sha = current.get("sha256") if isinstance(current, dict) else None
        current_scene = current.get("scene") if isinstance(current, dict) else None
        current_title = current.get("window_title") if isinstance(current, dict) else None
        in_file_dialog = self._is_save_or_file_dialog(current_scene, window_title=current_title)
        target_kind = "dialog_filename" if in_file_dialog else "document"
        if self.groundings and not in_file_dialog:
            self.action_history.append(
                {
                    "action": "type",
                    "target_kind": target_kind,
                    "outcome": "not_attempted",
                    "reason": "unclicked_grounding",
                }
            )
            raise ToolError(
                "You located a target with desktop_locate on this observation but have not "
                "clicked it yet. Call desktop_click with target_ref to focus the field before "
                "calling desktop_type.",
                code="wrong_field_context",
            )
        if (
            in_file_dialog
            and self.active_app in {"editor", "mousepad"}
            and not self._looks_like_filename(text)
            and not self._has_observed_document_content()
        ):
            self.action_history.append(
                {
                    "action": "type",
                    "target_kind": target_kind,
                    "outcome": "not_attempted",
                    "reason": "wrong_field_context",
                }
            )
            raise ToolError(
                "A Save/File dialog is open, but no document text has been entered yet. "
                "Cancel the Save dialog (press Escape or click Cancel), click the document "
                "editing area, type the document content first, and only then open Save As.",
                code="wrong_field_context",
            )
        if self._text_visible_in_scene(text, current_scene) and any(
            record["text"] == text
            and record["target_kind"] == target_kind
            and record["outcome"] == "confirmed"
            for record in self._typed_records
        ):
            self.action_history.append(
                {
                    "action": "type",
                    "target_kind": target_kind,
                    "outcome": "not_attempted",
                    "reason": "duplicate_desktop_action",
                }
            )
            raise ToolError(
                f"Text {text!r} is already visibly confirmed on screen; do not type it again.",
                code="duplicate_desktop_action",
            )
        if (
            self._typed_records
            and self._typed_records[-1]["text"] == text
            and self._typed_records[-1]["target_kind"] == target_kind
            and self._typed_records[-1]["outcome"] == "uncertain"
            and self._last_mutating_action == "type"
        ):
            self.action_history.append(
                {
                    "action": "type",
                    "target_kind": target_kind,
                    "outcome": "not_attempted",
                    "reason": "uncertain_desktop_action",
                }
            )
            raise ToolError(
                "Previous typing outcome was uncertain; verify screen state or click the "
                "target input field before retrying instead of repeating blindly.",
                code="uncertain_desktop_action",
            )
        result = self._exec(type_argv(text))
        if result.returncode != 0:
            self.action_history.append(
                {
                    "action": "type",
                    "target_kind": target_kind,
                    "outcome": "attempted",
                    "screen_changed": False,
                }
            )
            raise ToolError("type failed", code="tool_error")
        self._settle()
        observation = self.observe()
        screen_changed = before_sha is None or observation["sha256"] != before_sha
        after_scene = observation.get("scene")
        if self._text_visible_in_scene(text, after_scene) or (
            after_scene is None and screen_changed
        ):
            outcome = "confirmed"
        else:
            outcome = "uncertain"
        observation["typed_chars"] = len(text)
        observation["action_outcome"] = outcome
        observation["screen_changed"] = screen_changed
        observation["typed_target_kind"] = target_kind
        if outcome == "confirmed" and target_kind == "document":
            self._confirmed_doc_observation_id = str(observation["observation_id"])
        self._last_mutating_action = "type"
        self._typed_records.append(
            {
                "text": text,
                "target_kind": target_kind,
                "outcome": outcome,
                "screen_changed": screen_changed,
                "observation_id": observation["observation_id"],
            }
        )
        self.action_history.append(
            {
                "action": "type",
                "target_kind": target_kind,
                "typed_chars": len(text),
                "outcome": outcome,
                "screen_changed": screen_changed,
                "observation_id": observation["observation_id"],
            }
        )
        return observation

    def key(self, name: str) -> dict[str, Any]:
        current = (
            self.observations.get(self.current_observation_id)
            if self.current_observation_id
            else None
        )
        before_sha = current.get("sha256") if isinstance(current, dict) else None
        current_scene = current.get("scene") if isinstance(current, dict) else None
        current_title = current.get("window_title") if isinstance(current, dict) else None
        in_file_dialog = self._is_save_or_file_dialog(current_scene, window_title=current_title)
        if (
            name.strip().casefold() in {"return", "enter", "kp_enter"}
            and in_file_dialog
            and self.active_app in {"editor", "mousepad"}
            and self.require_nonempty_document
            and not self._has_observed_document_content()
        ):
            self.action_history.append(
                {
                    "action": "key",
                    "key": name,
                    "outcome": "not_attempted",
                    "reason": "empty_document_save_blocked",
                    "screen_changed": False,
                }
            )
            raise ToolError(
                "Cannot confirm Save with Return while the observed editor document is empty. "
                "Press Escape or click Cancel to dismiss the Save dialog, click the document "
                "editing canvas, type the required content, verify it appears on screen, and "
                "then save.",
                code="empty_document_save_blocked",
            )
        result = self._exec(key_argv(name))
        if result.returncode != 0:
            raise ToolError("key failed", code="tool_error")
        self._settle()
        observation = self.observe()
        screen_changed = before_sha is None or observation["sha256"] != before_sha
        outcome = "confirmed" if screen_changed else "uncertain"
        observation["action_outcome"] = outcome
        observation["screen_changed"] = screen_changed
        if (
            in_file_dialog
            and name.strip().casefold() in {"return", "enter", "kp_enter"}
            and not observation.get("in_file_dialog")
            and screen_changed
        ):
            self.file_saved_via_dialog = True
            observation["file_saved"] = True
            observation["summary"] = (
                f"{observation.get('summary') or ''}; file saved successfully; "
                "proceed to desktop_export_file (if requested) or finish"
            )
        if name.strip().casefold() in {"backspace", "delete"} and not in_file_dialog:
            self._confirmed_doc_observation_id = None
        self._last_mutating_action = "key"
        self.action_history.append(
            {
                "action": "key",
                "key": name,
                "outcome": outcome,
                "screen_changed": screen_changed,
                "observation_id": observation["observation_id"],
            }
        )
        return observation

    def scroll(self, direction: str, amount: int) -> dict[str, Any]:
        current = (
            self.observations.get(self.current_observation_id)
            if self.current_observation_id
            else None
        )
        before_sha = current.get("sha256") if isinstance(current, dict) else None
        result = self._exec(scroll_argv(direction, amount))
        if result.returncode != 0:
            raise ToolError("scroll failed", code="tool_error")
        self._settle()
        observation = self.observe()
        screen_changed = before_sha is None or observation["sha256"] != before_sha
        outcome = "confirmed" if screen_changed else "uncertain"
        observation["action_outcome"] = outcome
        observation["screen_changed"] = screen_changed
        self._last_mutating_action = "scroll"
        self.action_history.append(
            {
                "action": "scroll",
                "direction": direction,
                "outcome": outcome,
                "screen_changed": screen_changed,
                "observation_id": observation["observation_id"],
            }
        )
        return observation

    def import_file(
        self,
        *,
        source_path: Path,
        source_ref: str,
        target_name: str,
        mission_id: str,
        max_bytes: int = MAX_TRANSFER_BYTES,
    ) -> dict[str, Any]:
        from virtual_insanity.workspace import read_regular_file

        safe_name = validate_transfer_name(target_name)
        raw = read_regular_file(source_path, max_bytes=max_bytes)
        digest = validate_transfer_bytes(raw, max_bytes=max_bytes)
        script = (
            "import hashlib, os, sys; from pathlib import Path; "
            "root = Path(sys.argv[1]).resolve(); "
            "name = sys.argv[2]; "
            "dest = root / name; "
            "assert dest.parent.resolve() == root and not dest.is_symlink(), 'unsafe_path'; "
            "data = sys.stdin.buffer.read(); "
            "tmp = root / ('.tmp.' + name); "
            "tmp.write_bytes(data); "
            "os.replace(tmp, dest); "
            "print(hashlib.sha256(dest.read_bytes()).hexdigest())"
        )
        res = self._exec(
            ["python3", "-c", script, ALLOWED_TRANSFER_ROOT, safe_name],
            timeout=10.0,
            stdin_bytes=raw,
        )
        if res.returncode != 0:
            raise ToolError("desktop file import failed", code="workspace_path_rejected")
        worker_sha = res.stdout.decode("ascii", errors="ignore").strip()
        if worker_sha != digest:
            raise ToolError("desktop file import checksum mismatch", code="tool_error")
        provenance = TransferProvenance(
            direction="import",
            mission_id=mission_id,
            source_ref=source_ref,
            dest_ref=f"{ALLOWED_TRANSFER_ROOT}/{safe_name}",
            size_bytes=len(raw),
            sha256=digest,
            content_type=content_type_for_name(safe_name),
        ).model_dump()
        self.transfers.append(provenance)
        return {
            "target_name": safe_name,
            "desktop_path": f"{ALLOWED_TRANSFER_ROOT}/{safe_name}",
            "size_bytes": len(raw),
            "sha256": digest,
            "content_type": provenance["content_type"],
            "provenance": provenance,
        }

    def export_file(
        self,
        *,
        source_name: str,
        mission_id: str,
        max_bytes: int = MAX_TRANSFER_BYTES,
    ) -> tuple[bytes, dict[str, Any]]:
        safe_name = validate_transfer_name(source_name)
        script = (
            "import os, sys; from pathlib import Path; "
            "root = Path(sys.argv[1]).resolve(); "
            "name = sys.argv[2]; limit = int(sys.argv[3]); "
            "src = root / name; "
            "assert src.exists(), 'missing'; "
            "assert not src.is_symlink() and src.is_file(), 'unsafe_file'; "
            "assert src.resolve().parent == root, 'escape'; "
            "data = src.read_bytes(); "
            "assert 1 <= len(data) <= limit, 'size'; "
            "sys.stdout.buffer.write(data)"
        )
        res = self._exec(
            ["python3", "-c", script, ALLOWED_TRANSFER_ROOT, safe_name, str(max_bytes)],
            timeout=10.0,
        )
        if res.returncode != 0:
            detail = res.stderr.decode("utf-8", errors="replace").strip()
            if "missing" in detail:
                raise ToolError(f"desktop file {safe_name!r} does not exist", code="file_not_found")
            if "size" in detail:
                raise ToolError(
                    f"desktop file {safe_name!r} is empty or exceeds size limit",
                    code="empty_artifact",
                )
            raise ToolError(
                f"desktop file {safe_name!r} rejected by transfer boundary",
                code="workspace_path_rejected",
            )
        raw = res.stdout
        digest = validate_transfer_bytes(raw, max_bytes=max_bytes)
        if any(
            item.get("direction") == "export"
            and item.get("source_ref") == f"{ALLOWED_TRANSFER_ROOT}/{safe_name}"
            and item.get("sha256") == digest
            for item in self.transfers
        ):
            raise ToolError(
                f"desktop file {safe_name!r} with identical content was already exported; "
                "do not repeat identical exports",
                code="duplicate_desktop_action",
            )
        provenance = TransferProvenance(
            direction="export",
            mission_id=mission_id,
            source_ref=f"{ALLOWED_TRANSFER_ROOT}/{safe_name}",
            dest_ref=f"artifacts/{safe_name}",
            size_bytes=len(raw),
            sha256=digest,
            content_type=content_type_for_name(safe_name),
        ).model_dump()
        self.transfers.append(provenance)
        return raw, provenance

    def export_eval_state(self, dest: Path) -> None:
        if not self.container:
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        state = self._exec(
            ["cat", "/tmp/vi-desktop-state.json"], timeout=8.0, respect_deadline=False
        )
        if state.returncode == 0 and state.stdout:
            dest.write_bytes(state.stdout)
        report = self._exec(
            ["cat", "/home/viworker/mission-report.txt"], timeout=8.0, respect_deadline=False
        )
        if report.returncode == 0 and report.stdout:
            (dest.parent / "mission-report.txt").write_bytes(report.stdout)
        (dest.parent / "vision-usage.json").write_text(
            json.dumps(self.vision_usage), encoding="utf-8"
        )

    def close(self) -> None:
        self.closed = True
        name = self.container
        self.container = None
        if not name:
            return
        removed = _run(["docker", "rm", "-f", name], timeout=15.0)
        inspected = _run(["docker", "container", "inspect", name], timeout=8.0)
        if inspected.returncode == 0:
            raise ToolError("desktop container survived cleanup", code="tool_error")
        if removed.returncode != 0 and b"No such" not in removed.stderr:
            raise ToolError("desktop container cleanup failed", code="tool_error")

    def map_for_tests(self, box: GroundingBox) -> MappedPoint:
        return map_grounding(box, screen_w=self.screen_width, screen_h=self.screen_height)


def image_present() -> bool:
    if shutil.which("docker") is None:
        return False
    result = _run(["docker", "image", "inspect", IMAGE_NAME], timeout=8.0)
    return result.returncode == 0


def build_image(*, timeout: float = 600.0) -> None:
    if not DOCKERFILE_DIR.joinpath("Dockerfile").is_file():
        raise UnsupportedExecutionError(
            "desktop Dockerfile is missing", code="capability_unavailable"
        )
    result = _run(
        ["docker", "build", "-t", IMAGE_NAME, str(DOCKERFILE_DIR)],
        timeout=timeout,
    )
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", errors="replace")[-400:]
        raise UnsupportedExecutionError(
            f"desktop image build failed: {detail}",
            code="capability_unavailable",
        )


def inspect_desktop_runtime(
    *, live_probe: bool = False, skip_live_probe: bool = False
) -> dict[str, Any]:
    global _PROBE
    docker = shutil.which("docker") is not None
    present = image_present() if docker else False
    if not docker:
        return {
            "docker": False,
            "image": False,
            "isolation": False,
            "operational": False,
            "reason": "docker is not available",
        }
    args = docker_run_args(
        name="vi-desk-probe-shape", apps=("fixture",), mission="click", layout_seed=1
    )
    isolation = not isolation_violations(args)
    if not present:
        return {
            "docker": True,
            "image": False,
            "isolation": isolation,
            "operational": False,
            "reason": f"worker image {IMAGE_NAME} is not built",
        }
    if skip_live_probe:
        return {
            "docker": True,
            "image": True,
            "isolation": isolation,
            "operational": False,
            "reason": "graphical launch deferred until first authorized use",
        }
    if not live_probe and _PROBE is not None:
        return _PROBE
    if not live_probe and os.environ.get("VI_DESKTOP_PROBE", "0") not in {"1", "true", "yes"}:
        return {
            "docker": True,
            "image": True,
            "isolation": isolation,
            "operational": False,
            "reason": "live graphical probe not run; set VI_DESKTOP_PROBE=1",
        }
    session = DesktopSession()
    try:
        observation = session.start(
            apps=["fixture"],
            mission="click",
            layout_seed=1,
            timeout_seconds=25.0,
        )
        operational = int(observation.get("width") or 0) >= 64
        probe = {
            "docker": True,
            "image": True,
            "isolation": isolation,
            "operational": operational,
            "reason": None if operational else "screenshot probe failed",
            "width": observation.get("width"),
            "height": observation.get("height"),
        }
        _PROBE = probe
        return probe
    except Exception as exc:
        return {
            "docker": True,
            "image": True,
            "isolation": isolation,
            "operational": False,
            "reason": str(exc)[:200],
        }
    finally:
        session.close()
