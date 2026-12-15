"""Per-mission isolated X11 session. Models never receive docker or shell access."""

from __future__ import annotations

import base64
import hashlib
import io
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
        created = _run(args, timeout=min(30.0, timeout_seconds))
        if created.returncode != 0:
            detail = created.stderr.decode("utf-8", errors="replace")[:200]
            raise UnsupportedExecutionError(
                f"desktop worker failed to start: {detail}",
                code="capability_unavailable",
            )
        self.container = name
        deadline = time.monotonic() + min(20.0, timeout_seconds)
        last_error = "desktop session was not ready"
        observation: dict[str, Any] | None = None
        while time.monotonic() < deadline:
            try:
                observation = self.observe()
                state = self._exec(["cat", "/tmp/vi-desktop-state.json"], timeout=5.0)
                if observation.get("width") == SCREEN_WIDTH and state.returncode == 0:
                    return observation
            except ToolError as exc:
                last_error = str(exc)
            time.sleep(0.4)
        self.close()
        raise UnsupportedExecutionError(last_error, code="capability_unavailable")

    def _exec(
        self, inner: list[str], *, timeout: float = 8.0
    ) -> subprocess.CompletedProcess[bytes]:
        if self.closed or not self.container:
            raise ToolError("desktop session is not running", code="operation_cancelled")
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
            *inner,
        ]
        return _run(argv, timeout=timeout)

    def observe(self) -> dict[str, Any]:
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
        if self.record_dir is not None:
            (self.record_dir / f"{observation_id}.png").write_bytes(blob)
        summary = f"{width}x{height} desktop observation {observation_id}; app={self.active_app}"
        return {
            "observation_id": observation_id,
            "generation": self.generation,
            "width": width,
            "height": height,
            "sha256": digest,
            "active_app": self.active_app,
            "summary": summary,
            "untrusted": True,
        }

    def locate(self, description: str, *, observation_id: str | None = None) -> dict[str, Any]:
        target_id = observation_id or self.current_observation_id
        if target_id is None or target_id not in self.observations:
            raise ToolError("locate requires a current screenshot", code="stale_element")
        if target_id != self.current_observation_id:
            raise ToolError("element reference is stale", code="stale_element")
        record = self.observations[target_id]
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
                timeout=120.0,
            )
        text = str(payload.get("response") or "")
        self.last_grounding_text = text[:500]
        mapped = map_grounding(
            parse_grounding_text(text),
            screen_w=int(record["width"]),
            screen_h=int(record["height"]),
        )
        return {
            "observation_id": target_id,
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

    def click(self, *, x: int | None, y: int | None, observation_id: str | None) -> dict[str, Any]:
        px, py, _obs = self._require_point(x=x, y=y, observation_id=observation_id)
        result = self._exec(click_argv(px, py))
        if result.returncode != 0:
            raise ToolError("click failed", code="tool_error")
        observation = self.observe()
        observation["clicked"] = {"x": px, "y": py}
        return observation

    def type_text(self, text: str) -> dict[str, Any]:
        result = self._exec(type_argv(text))
        if result.returncode != 0:
            raise ToolError("type failed", code="tool_error")
        observation = self.observe()
        observation["typed_chars"] = len(text)
        return observation

    def key(self, name: str) -> dict[str, Any]:
        result = self._exec(key_argv(name))
        if result.returncode != 0:
            raise ToolError("key failed", code="tool_error")
        return self.observe()

    def scroll(self, direction: str, amount: int) -> dict[str, Any]:
        result = self._exec(scroll_argv(direction, amount))
        if result.returncode != 0:
            raise ToolError("scroll failed", code="tool_error")
        return self.observe()

    def export_eval_state(self, dest: Path) -> None:
        if not self.container:
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        state = self._exec(["cat", "/tmp/vi-desktop-state.json"], timeout=8.0)
        if state.returncode == 0 and state.stdout:
            dest.write_bytes(state.stdout)
        report = self._exec(["cat", "/home/viworker/mission-report.txt"], timeout=8.0)
        if report.returncode == 0 and report.stdout:
            (dest.parent / "mission-report.txt").write_bytes(report.stdout)

    def close(self) -> None:
        self.closed = True
        name = self.container
        self.container = None
        if not name:
            return
        _run(["docker", "rm", "-f", name], timeout=15.0)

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


def inspect_desktop_runtime(*, live_probe: bool = False) -> dict[str, Any]:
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
