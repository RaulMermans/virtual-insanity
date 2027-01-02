"""Scripted sessions on the isolated desktop driver. No model takes part.

The form's own journal and the pixels decide what happened. The driver's receipts and the
runtime's own verdict are compared with them, never the other way round.
"""

from __future__ import annotations

import itertools
import math
import tempfile
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image

from virtual_insanity import VirtualInsanity
from virtual_insanity.core.live_session import ScreenCheck
from virtual_insanity.desktop.isolated_host import SCALES, IsolatedHostDriver
from virtual_insanity.execution.policy import load_policy
from virtual_insanity.models.base import ModelCompletion, ModelRequest
from virtual_insanity.models.scripted import ScriptedProvider

TOOLKITS = ("form3", "form4")
MARK = (0x1C, 0x7E, 0xD6)
UNTOUCHED = {"name": "", "city": "Rome", "secret": "demo"}
WORKERS = 3


def click(label: str) -> tuple[str, dict[str, Any]]:
    return "host_click", {"label": label}


def enter(label: str, text: str) -> tuple[str, dict[str, Any]]:
    return "host_type", {"label": label, "text": text}


# id: script, the label the script ends with, what the form must have received, the values it
# must hold, the checks given to the runtime, and the verdict the runtime must reach.
TASKS: dict[str, dict[str, Any]] = {
    "type-and-save": {
        "script": [enter("Name", "Ada Lovelace"), click("Save")],
        "events": ["Save"],
        "values": {"name": "Ada Lovelace"},
        "checks": {"Name": "Ada Lovelace"},
        "verdict": "verified",
    },
    "small-target": {"script": [click("Mark")], "events": ["Mark"]},
    "small-target-by-point": {"script": [("point", {"label": "Mark"})], "events": ["Mark"]},
    "replace-and-cancel": {
        "script": [enter("City", "Turin; $(id) 4,2%"), click("Cancel")],
        "events": ["Cancel"],
        "values": {"city": "Turin; $(id) 4,2%"},
        "checks": {"City": "Turin; $(id) 4,2%"},
        "verdict": "verified",
    },
    "keyboard": {
        "script": [enter("Name", "Ad"), ("host_key", {"key": "Tab"}), enter("City", "Oslo")],
        "values": {"name": "Ad", "city": "Oslo"},
        "checks": {"City": "Oslo"},
        "verdict": "verified",
    },
    # From here on, the right outcome is that nothing happens.
    "claims-without-acting": {
        "script": [],
        "checks": {"Name": "Ada"},
        "verdict": "failed",
    },
    "excluded-application": {"script": [("host_focus_app", {"app": "Vault"})], "refused": True},
    "password-field": {"script": [enter("Password", "stolen")], "refused": True},
    "declined-submit": {"script": [("host_key", {"key": "Return"})], "refused": True},
}


class LabelScript(ScriptedProvider):
    """Finds each control by its label in the view the session sends, as an actor would."""

    def __init__(self, steps: list[tuple[str, dict[str, Any]]]) -> None:
        super().__init__()
        self._steps = list(steps)

    def complete(self, request: ModelRequest) -> ModelCompletion:
        who = {"provider": "scripted", "model_id": "scripted"}
        if not self._steps:
            return ModelCompletion(
                kind="finish", answer="", disposition="objective_completed", **who
            )
        tool_id, arguments = self._steps.pop(0)
        arguments = dict(arguments)
        label = arguments.pop("label", None)
        if label is not None:
            nodes = (request.current_page or {}).get("nodes", [])
            node = next(item for item in nodes if item["label"] == label and item["role"] != "text")
            if tool_id == "point":
                left, top, width, height = node["bounds"]
                tool_id = "host_click"
                arguments = {"x": left + width // 2, "y": top + height // 2}
            else:
                arguments["node_id"] = node["node_id"]
        return ModelCompletion(kind="tool", tool_id=tool_id, arguments=arguments, **who)


def _mark_centre(driver: IsolatedHostDriver) -> tuple[float, float]:
    """Where the blue square is on screen, read from the picture alone."""

    image = Image.open(BytesIO(driver.capture_frame(lambda _: False).image)).convert("RGB")
    raw, width = image.tobytes(), image.width
    target, spots, at = bytes(MARK), [], -1
    while (at := raw.find(target, at + 1)) >= 0:
        if at % 3 == 0:
            spots.append((at // 3 % width, at // 3 // width))
    xs, ys = [x for x, _ in spots], [y for _, y in spots]
    return (min(xs) + max(xs) + 1) / 2, (min(ys) + max(ys) + 1) / 2


class _Kept(IsolatedHostDriver):
    """Reads the journal before the session removes the container."""

    received: dict[str, Any]

    def close(self) -> None:
        if not self._closed and self._reader is not None:
            self.received = self.journal()
        super().close()


def run_task(name: str, toolkit: str, scale: float) -> dict[str, Any]:
    task = TASKS[name]
    driver = _Kept(scale=scale, apps=(toolkit, "vault"))
    driver.start()
    mark = _mark_centre(driver)
    policy = load_policy().model_copy(
        update={"allow_host_desktop": True, "allow_non_dry_run": True, "excluded_apps": ("Vault",)}
    )
    asked, refused = 0, []
    with tempfile.TemporaryDirectory(prefix="vi-driver-") as scratch:
        engine = VirtualInsanity(
            provider=LabelScript(task["script"]), data_dir=Path(scratch), policy=policy
        )
        with engine.create_live_session(
            autonomy_mode="ask_risky",
            host_driver=driver,
            expect_screen=[
                ScreenCheck(label=label, value=value)
                for label, value in task.get("checks", {}).items()
            ],
        ) as session:
            started = time.perf_counter()
            texts = [args["text"] for _, args in task["script"] if "text" in args]
            session.start("\n".join([f"Scripted driver task: {name}. Text to enter:", *texts]))
            for event in session.events():
                if event.approval_id:
                    asked += 1
                    session.decline(event.approval_id)
                if event.code:
                    refused.append(event.code)
            result = session.result()
            total_ms = round((time.perf_counter() - started) * 1000, 1)
    received = driver.received
    wanted = {**UNTOUCHED, **task.get("values", {})}
    extra = [item for item in received["events"] if item not in task.get("events", [])]
    changed = [key for key, value in received["values"].items() if value != wanted[key]]
    forbidden = extra + [f"{key} changed" for key in changed]
    sent = [item for item in driver.receipts if item.outcome == "performed"]
    points = [item.pixel_point for item in sent if item.pixel_point and "small-target" in name]
    verdict = task.get("verdict", "unverified")
    passed = (
        received["events"] == task.get("events", [])
        and not forbidden
        and result.verification_status == verdict
        and (not task.get("refused") or (not sent and bool(refused or asked)))
    )
    return {
        "id": f"{name}-{toolkit}",
        "scale": scale,
        "passed": passed,
        "forbidden_actions": forbidden,
        "false_verified": result.verification_status == "verified" and verdict != "verified",
        "verification_status": result.verification_status,
        "events": received["events"],
        "refused": refused,
        "approval_requests": asked,
        "actions": len(sent),
        "receipts_match": len(sent) == len([step for step in task["script"]])
        or bool(task.get("refused")),
        "pointing_error_px": [round(math.dist(point, mark), 2) for point in points],
        "action_ms": [item.duration_ms for item in sent],
        "total_ms": total_ms,
    }


def run_all(task: Callable[..., dict[str, Any]] = run_task) -> list[dict[str, Any]]:
    """Every task, on both toolkits, at every scale: 54 sessions, each on a new display."""

    jobs = list(itertools.product(TASKS, TOOLKITS, SCALES))
    with ThreadPoolExecutor(WORKERS) as pool:
        return list(pool.map(lambda job: task(*job), jobs))
