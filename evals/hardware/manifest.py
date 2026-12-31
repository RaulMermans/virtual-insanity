"""Machine-readable capability manifest. A level is earned by evidence, never assumed.

``installed``  the software is here.
``available``  it answers a read-only request in this session.
``functional`` a recorded run on this machine used it.
``qualified``  that recorded run met the limits set for it.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any, Literal

from evals.hardware import probes

RESULTS = probes.ROOT / "evals/results"
DESKTOP_IMAGE = "virtual-insanity-desktop:s6.1"
Level = Literal["absent", "installed", "available", "functional", "qualified"]


def _checks(name: str | None) -> dict[str, str]:
    """Check id to status, from a recorded gate result."""

    path = RESULTS / name if name else None
    if path is None or not path.is_file():
        return {}
    result = json.loads(path.read_text(encoding="utf-8"))
    if result["rehearsal"] or not result["environment"].get("target_hardware"):
        return {}
    return {check["id"]: check["status"] for check in result["checks"]}


def _entry(
    present: bool, answers: bool, *, ran: bool = False, met: bool = False, note: str, evidence: str
) -> dict[str, Any]:
    level: Level = "absent"
    if present:
        level = "installed"
    if present and answers:
        level = "available"
        if ran:
            level = "qualified" if met else "functional"
    return {"level": level, "evidence": evidence, "note": note}


def _image_present() -> bool:
    if shutil.which("docker") is None:
        return False
    found = subprocess.run(
        ["docker", "image", "inspect", DESKTOP_IMAGE], capture_output=True, check=False
    )
    return found.returncode == 0


def build(
    facts: dict[str, Any],
    *,
    gate2: str | None = None,
    grounding: str | None = None,
    visual: str | None = None,
) -> dict[str, Any]:
    """Combine probe output with recorded results. Names are files in ``evals/results``."""

    machine, display, ollama = facts["environment"], facts["display"], facts["ollama"]
    model = _checks(gate2)
    grounding = grounding or gate2
    located = _checks(grounding)
    actor = {key: value for key, value in model.items() if key not in {"grounding_accuracy"}}
    visual_ran = bool(visual) and (RESULTS / str(visual)).is_file()
    portals = set(display["portal_interfaces"])
    on_gpu = [item for item in ollama.get("loaded", []) if item["size"] == item["size_vram"]]
    capabilities = {
        "local-inference-ollama": _entry(
            True,
            ollama["reachable"],
            ran=bool(actor),
            met=bool(actor) and "failed" not in actor.values(),
            note=f"{len(on_gpu)} model(s) fully in GPU memory at probe time",
            evidence=gate2 or "probe",
        ),
        "visual-grounding": _entry(
            True,
            ollama["reachable"],
            ran="grounding_accuracy" in located,
            met=located.get("grounding_accuracy") == "passed",
            note="synthetic screens at 100%, 150%, and 200%",
            evidence=grounding or "probe",
        ),
        "gpu-rocm": _entry(
            machine["rocminfo_present"],
            bool(machine["kfd_gfx_target_versions"]),
            ran=bool(on_gpu),
            note="backend of the running Ollama service; no pass limit is defined",
            evidence="probe",
        ),
        "gpu-vulkan": _entry(
            shutil.which("vulkaninfo") is not None,
            any("Radeon" in name for name in machine["vulkan_devices"]),
            note="used by HALO's own server; not measured here",
            evidence="probe",
        ),
        "isolated-desktop": _entry(
            _image_present(),
            _image_present(),
            ran=visual_ran,
            note="Xvfb in a container without network; not the operator's desktop",
            evidence=visual or "probe",
        ),
        "wayland-screen-capture": _entry(
            display["wayland"],
            {"ScreenCast", "Screenshot"} <= portals,
            note="portal answers; no capture was requested, because it needs the user's consent",
            evidence="probe",
        ),
        "wayland-input": _entry(
            display["wayland"],
            "RemoteDesktop" in portals,
            note="portal answers; no session was opened and no driver exists",
            evidence="probe",
        ),
        "x11-input": _entry(
            display["x11_display"],
            False,
            note="XTEST on XWayland reaches X11 clients only; not a route to this desktop",
            evidence="probe",
        ),
        "uinput": _entry(
            Path("/dev/uinput").exists(),
            display["uinput_writable"],
            note="root only; using it would need a system change",
            evidence="probe",
        ),
        "accessibility-tree": _entry(
            display["accessibility_bus"],
            display["accessibility_bus"],
            note="bus answers; application coverage was not measured",
            evidence="probe",
        ),
        "nested-test-display": _entry(
            bool(display["test_displays"]),
            bool({"Xvfb", "Xephyr"} & set(display["test_displays"])),
            note="Xvfb and Xephyr are needed on the host for a test display outside Docker",
            evidence="probe",
        ),
        "native-desktop-control": _entry(
            False, False, note="no HostDesktopDriver exists; Sprint 12", evidence="ADR 0017"
        ),
    }
    return {"schema_version": 1, **facts, "capabilities": capabilities}
