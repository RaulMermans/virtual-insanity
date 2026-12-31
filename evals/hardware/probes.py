"""Read-only facts about this machine. Nothing is installed, captured, or clicked.

Hostnames, user names, and serial numbers are left out on purpose: results are committed.
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Any

from virtual_insanity.core.errors import ProviderError
from virtual_insanity.models.ollama import ollama_json

ROOT = Path(__file__).resolve().parents[2]
TARGET_CPU = "RYZEN AI MAX+ 395"


def _read(path: str | Path) -> str | None:
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None


def run(*command: str, timeout: float = 10.0) -> str | None:
    """Output of a read-only tool, or None if it is missing or fails."""

    if shutil.which(command[0]) is None:
        return None
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def _field(text: str | None, key: str, separator: str) -> str | None:
    for line in (text or "").splitlines():
        name, found, value = line.partition(separator)
        if found and name.strip() == key:
            return value.strip().strip('"')
    return None


def _memory_gib() -> float | None:
    total = _field(_read("/proc/meminfo"), "MemTotal", ":")
    return None if total is None else round(int(total.split()[0]) / 1024**2, 1)


def available_memory_mib() -> int | None:
    free = _field(_read("/proc/meminfo"), "MemAvailable", ":")
    return None if free is None else int(free.split()[0]) // 1024


def _gpus() -> list[dict[str, Any]]:
    """AMD memory pools come from sysfs. GTT is the unified memory the GPU may borrow."""

    found = []
    for device in sorted(Path("/sys/class/drm").glob("card[0-9]*/device")):
        if "-" in device.parent.name or _read(device / "vendor") is None:
            continue
        pools = {
            name: int(value) // 1024**2
            for name in ("vram", "gtt")
            if (value := _read(device / f"mem_info_{name}_total")) is not None
        }
        found.append(
            {
                "vendor": _read(device / "vendor"),
                "device": _read(device / "device"),
                "memory_mib": pools,
            }
        )
    return found


class PeakMemory:
    """Highest whole-machine memory use while a block runs. Other programs are included."""

    def __init__(self, interval_seconds: float = 0.5) -> None:
        self._interval = interval_seconds
        self._done = threading.Event()
        self._thread = threading.Thread(target=self._watch, daemon=True)
        self.start: dict[str, int] = {}
        self.peak: dict[str, int] = {}

    @staticmethod
    def read() -> dict[str, int]:
        used = {}
        for name in ("vram", "gtt"):
            for path in Path("/sys/class/drm").glob(f"card[0-9]*/device/mem_info_{name}_used"):
                if (value := _read(path)) is not None:
                    used[f"{name}_used_mib"] = int(value) // 1024**2
        total = _field(_read("/proc/meminfo"), "MemTotal", ":")
        free = available_memory_mib()
        if total is not None and free is not None:
            used["system_used_mib"] = int(total.split()[0]) // 1024 - free
        return used

    def _watch(self) -> None:
        while not self._done.wait(self._interval):
            self._keep(self.read())

    def _keep(self, seen: dict[str, int]) -> None:
        self.peak = {key: max(value, self.peak.get(key, 0)) for key, value in seen.items()}

    def __enter__(self) -> PeakMemory:
        self.start = self.read()
        self._keep(self.start)
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._done.set()
        self._thread.join()


def _gfx_targets() -> list[str]:
    nodes = Path("/sys/class/kfd/kfd/topology/nodes").glob("*/properties")
    versions = [_field(_read(path), "gfx_target_version", " ") for path in sorted(nodes)]
    return [version for version in versions if version not in {None, "0"}]  # type: ignore[misc]


def environment() -> dict[str, Any]:
    release = _read("/etc/os-release")
    cpu = _field(_read("/proc/cpuinfo"), "model name", ":") or platform.processor()
    vulkan = run("vulkaninfo", "--summary")
    return {
        "cpu": cpu,
        "target_hardware": TARGET_CPU in cpu.upper(),
        "memory_gib": _memory_gib(),
        "os": _field(release, "PRETTY_NAME", "=") or platform.system(),
        "kernel": platform.release(),
        "python": platform.python_version(),
        "gpus": _gpus(),
        "kfd_gfx_target_versions": _gfx_targets(),
        "vulkan_devices": [
            line.partition("=")[2].strip()
            for line in (vulkan or "").splitlines()
            if line.strip().startswith("deviceName")
        ],
        "rocminfo_present": shutil.which("rocminfo") is not None,
        "git_commit": run("git", "-C", str(ROOT), "rev-parse", "HEAD"),
        "git_dirty": bool(run("git", "-C", str(ROOT), "status", "--porcelain")),
    }


def _monitors() -> list[dict[str, str]]:
    """Mode, scale, and position from GNOME's own tool. Names and serials are left out."""

    # gdctl needs the system interpreter: the project's own has no GObject bindings.
    text = run("/usr/bin/python3", "/usr/bin/gdctl", "show") or ""
    modes = [line.split("──")[1] for line in text.splitlines() if "@" in line and "──" in line]
    logical = text.partition("Logical monitors:")[2].splitlines()
    fields = {
        key: [line.partition(f"{key}: ")[2] for line in logical if f"{key}: " in line]
        for key in ("Position", "Scale", "Primary")
    }
    return [
        {"mode": mode, "position": position, "scale": scale, "primary": primary}
        for mode, position, scale, primary in zip(modes, *fields.values(), strict=False)
    ]


def display() -> dict[str, Any]:
    """What a native driver would have to work with. Reads settings, never pixels."""

    x_extensions = run("xdpyinfo") or ""
    portal = run(
        "busctl",
        "--user",
        "introspect",
        "org.freedesktop.portal.Desktop",
        "/org/freedesktop/portal/desktop",
    )
    return {
        "session_type": os.environ.get("XDG_SESSION_TYPE"),
        "desktop": os.environ.get("XDG_CURRENT_DESKTOP"),
        "wayland": bool(os.environ.get("WAYLAND_DISPLAY")),
        "x11_display": bool(os.environ.get("DISPLAY")),
        "x11_extensions": [
            name for name in ("XTEST", "DAMAGE", "XFIXES", "RANDR") if name in x_extensions
        ],
        "portal_interfaces": [
            name for name in ("RemoteDesktop", "ScreenCast", "Screenshot") if name in (portal or "")
        ],
        "accessibility_bus": run(
            "gdbus",
            "call",
            "--session",
            "--dest",
            "org.a11y.Bus",
            "--object-path",
            "/org/a11y/bus",
            "--method",
            "org.a11y.Bus.GetAddress",
        )
        is not None,
        "monitors": _monitors(),
        "uinput_writable": os.access("/dev/uinput", os.W_OK),
        "test_displays": [
            name for name in ("Xvfb", "Xephyr", "Xwayland", "weston") if shutil.which(name)
        ],
    }


def ollama(base_url: str) -> dict[str, Any]:
    """Version, installed tags with digests, and what is loaded now."""

    try:
        version = ollama_json("/api/version", base_url=base_url, timeout=3).get("version")
        tags = ollama_json("/api/tags", base_url=base_url, timeout=5).get("models") or []
        loaded = ollama_json("/api/ps", base_url=base_url, timeout=5).get("models") or []
    except ProviderError as exc:
        return {"reachable": False, "error": exc.code}
    return {
        "reachable": True,
        "version": version,
        "models": {
            item["name"]: {
                "digest": item.get("digest"),
                "bytes": item.get("size"),
                "quantization": (item.get("details") or {}).get("quantization_level"),
                "parameters": (item.get("details") or {}).get("parameter_size"),
            }
            for item in tags
        },
        "loaded": [
            {key: item.get(key) for key in ("name", "size", "size_vram", "context_length")}
            for item in loaded
        ],
    }


def raw_inference(
    model_id: str, *, base_url: str, timeout: float, run_number: int
) -> dict[str, float | int]:
    """Ollama's own counters for one prompt, without the runtime around it."""

    # The leading number keeps the prompt cache from hiding the cost of reading the prompt.
    prompt = f"Run {run_number}. List the numbers from 1 to 60, separated by commas. " + json.dumps(
        [{"id": f"n{index}", "role": "button", "label": f"Row {index}"} for index in range(60)]
    )
    body = ollama_json(
        "/api/generate",
        {
            "model": model_id,
            "prompt": prompt,
            "stream": False,
            "think": False,
            "options": {"temperature": 0, "num_predict": 256},
        },
        base_url=base_url,
        timeout=timeout,
    )

    def rate(count: str, duration: str) -> float:
        return round(int(body.get(count) or 0) / max(1, int(body.get(duration) or 0)) * 1e9, 1)

    return {
        "load_ms": round(int(body.get("load_duration") or 0) / 1e6, 1),
        "prompt_tokens": int(body.get("prompt_eval_count") or 0),
        "prompt_tokens_per_second": rate("prompt_eval_count", "prompt_eval_duration"),
        "output_tokens": int(body.get("eval_count") or 0),
        "output_tokens_per_second": rate("eval_count", "eval_duration"),
    }
