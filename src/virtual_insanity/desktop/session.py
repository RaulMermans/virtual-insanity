"""Per-mission isolated X11 session. Models never receive docker or shell access."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

from virtual_insanity.core.errors import ToolError, UnsupportedExecutionError
from virtual_insanity.desktop.grounding import (
    GroundingBox,
    MappedPoint,
    grounding_prompt,
    map_grounding,
    parse_grounding_text,
    parse_scene_text,
    scene_prompt,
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


def _run(argv: list[str], *, timeout: float) -> subprocess.CompletedProcess[bytes]:
    try:
        return subprocess.run(
            argv,
            check=False,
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
        self, inner: list[str], *, timeout: float = 8.0, respect_deadline: bool = True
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
        result = _run(argv, timeout=timeout)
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
        record = {
            "observation_id": observation_id,
            "generation": self.generation,
            "width": width,
            "height": height,
            "sha256": digest,
            "active_app": self.active_app,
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
        return {
            "observation_id": observation_id,
            "generation": self.generation,
            "width": width,
            "height": height,
            "sha256": digest,
            "active_app": self.active_app,
            "summary": summary,
            "scene": scene,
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
        prompt = grounding_prompt(
            description[:240], width=int(record["width"]), height=int(record["height"])
        )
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
                    "stream": False,
                    "options": {"temperature": 0, "num_predict": 160},
                },
                timeout=min(120.0, remaining),
            )
        text = str(payload.get("response") or "")
        self.last_grounding_text = text[:500]
        usage = {
            "kind": "locate",
            "observation_id": target_id,
            "prompt_tokens": payload.get("prompt_eval_count"),
            "completion_tokens": payload.get("eval_count"),
        }
        if self.diagnostics_enabled:
            usage["raw_response"] = text[:500]
        self.vision_usage.append(usage)
        box = parse_grounding_text(text)
        if self.grounded_clicks and box.coord_space is None:
            raise ToolError("grounding omitted coordinate convention", code="invalid_coordinates")
        mapped = map_grounding(
            box,
            screen_w=int(record["width"]),
            screen_h=int(record["height"]),
        )
        ref = f"target-{self.generation:04d}-{len(self.groundings) + 1:02d}"
        self.groundings[ref] = {
            "observation_id": target_id,
            "sha256": record["sha256"],
            "x": mapped.x,
            "y": mapped.y,
        }
        return {
            "observation_id": target_id,
            "target_ref": ref,
            "x": mapped.x,
            "y": mapped.y,
            "bbox": list(mapped.bbox) if mapped.bbox else None,
            "coord_space": mapped.coord_space,
            "uncertainty": mapped.uncertainty,
            "label": mapped.label or description[:64],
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

    def click(
        self,
        *,
        x: int | None,
        y: int | None,
        observation_id: str | None,
        target_ref: str | None = None,
    ) -> dict[str, Any]:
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
        px, py, _obs = self._require_point(x=x, y=y, observation_id=observation_id)
        result = self._exec(click_argv(px, py))
        if result.returncode != 0:
            raise ToolError("click failed", code="tool_error")
        self._settle()
        self._pending_click = (px, py)
        observation = self.observe()
        observation["clicked"] = {"x": px, "y": py}
        return observation

    def type_text(self, text: str) -> dict[str, Any]:
        result = self._exec(type_argv(text))
        if result.returncode != 0:
            raise ToolError("type failed", code="tool_error")
        self._settle()
        observation = self.observe()
        observation["typed_chars"] = len(text)
        return observation

    def key(self, name: str) -> dict[str, Any]:
        result = self._exec(key_argv(name))
        if result.returncode != 0:
            raise ToolError("key failed", code="tool_error")
        self._settle()
        return self.observe()

    def scroll(self, direction: str, amount: int) -> dict[str, Any]:
        result = self._exec(scroll_argv(direction, amount))
        if result.returncode != 0:
            raise ToolError("scroll failed", code="tool_error")
        self._settle()
        return self.observe()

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
