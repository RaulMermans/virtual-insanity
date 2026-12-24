#!/usr/bin/env python3
"""Offline smoke run of the live session: fast path, policy, fake host desktop, fixture browser.

    make live-smoke
    VI_LIVE_SMOKE_PROVIDER=ollama VI_MODEL_ID=<installed tag> make live-smoke

The second form sends the two ``model`` checks to local Ollama; the rest stay scripted. The
host desktop is always the in-memory fake, so nothing on this machine is clicked. Times are
wall-clock for this run, not a benchmark.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from virtual_insanity.browser.runtime import probe_browser
from virtual_insanity.browser.session import BrowserSession
from virtual_insanity.config import Settings
from virtual_insanity.core.errors import VirtualInsanityError
from virtual_insanity.core.live_session import LiveResult, LiveSession
from virtual_insanity.desktop.fake_host import FakeHostDriver
from virtual_insanity.desktop.host_driver import AccessibilityNode, HostActuator, HostWindow
from virtual_insanity.execution.autonomy import ApprovalDecision, AutonomyMode
from virtual_insanity.execution.base import LiveActuator
from virtual_insanity.execution.policy import ExecutionPolicy, load_policy
from virtual_insanity.execution.tool_actuator import ToolActuator
from virtual_insanity.models.base import ModelCompletion, ModelProvider, ModelRequest
from virtual_insanity.models.factory import provider_from_settings
from virtual_insanity.models.scripted import ScriptedProvider
from virtual_insanity.workspace import create_workspace

SITE = Path(__file__).resolve().parents[1] / "evals/fixtures/browser/site"
SITE_CODE = "Northwind-42"  # Shown on the fixture page /metrics.html.


class SmokeError(Exception):
    """A check ran and its outcome was wrong."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SmokeError(message)


def tool(tool_id: str, **arguments: Any) -> ModelCompletion:
    return ModelCompletion(
        kind="tool",
        provider="scripted",
        model_id="scripted",
        tool_id=tool_id,
        arguments=arguments,
    )


def finish(answer: str) -> ModelCompletion:
    return ModelCompletion(
        kind="finish",
        provider="scripted",
        model_id="scripted",
        answer=answer,
        disposition="objective_completed",
    )


def fake_desktop() -> FakeHostDriver:
    def node(node_id: str, role: str, label: str, top: int, value: str | None = None) -> Any:
        return AccessibilityNode(
            node_id=node_id,
            window_id="notes",
            app="Notes",
            role=role,
            label=label,
            value=value,
            bounds=(40, top, 200, 40),
            interactive=True,
        )

    return FakeHostDriver(
        windows=[
            HostWindow(window_id="notes", app="Notes", title="Draft", bounds=(0, 0, 800, 600)),
            HostWindow(window_id="vault", app="1Password", bounds=(850, 0, 400, 600)),
        ],
        nodes=[
            node("n1", "textbox", "Note body", 100, ""),
            node("n2", "button", "Bold", 160),
            node("n3", "button", "Send", 220),
        ],
    )


class PageReader(ScriptedProvider):
    """Scripted, but answers from the page it was shown, so an unread page fails the check."""

    def complete(self, request: ModelRequest) -> ModelCompletion:
        completion = super().complete(request)
        if completion.kind == "finish":
            text = str((request.current_page or {}).get("text"))
            found = re.search(r"Active site code:\s*(\S+)", text)
            completion.answer = found.group(1) if found else "not found"
        return completion


@dataclass
class Context:
    policy: ExecutionPolicy
    workdir: Path
    model: ModelProvider | None  # None means scripted.

    def session(
        self,
        actuator: LiveActuator,
        script: list[ModelCompletion] | ScriptedProvider,
        mode: AutonomyMode,
        *,
        model: bool = False,
        capabilities: dict[str, Any] | None = None,
    ) -> LiveSession:
        provider: ModelProvider
        if model and self.model is not None:
            provider = self.model
        else:
            provider = ScriptedProvider(script) if isinstance(script, list) else script
        return LiveSession(
            provider=provider,
            actuator=actuator,
            policy=self.policy,
            mode=mode,
            capabilities=capabilities or {},
            max_steps=8,
            timeout_seconds=240,
        )


def completed(result: LiveResult) -> None:
    detail = result.error_message or result.hold_reason or ""
    require(result.state.value == "completed", f"ended {result.state.value} {detail}".strip())


# --- checks ----------------------------------------------------------------------------


def fast_path(ctx: Context) -> str:
    host = fake_desktop()
    result = ctx.session(HostActuator(host, ctx.policy), [], AutonomyMode.ASK_RISKY).run(
        "scroll down"
    )
    completed(result)
    require(host.scroll_offset > 0, "the fake desktop did not scroll")
    return "scrolled with an empty model script, so no model call was possible"


def host_edit(ctx: Context) -> str:
    host = fake_desktop()
    script = [tool("host_type", node_id="n1", text="hello"), finish("typed")]
    session = ctx.session(
        HostActuator(host, ctx.policy), script, AutonomyMode.ASK_RISKY, model=True
    )
    completed(session.run("Type exactly hello into the Note body text field, then finish."))
    body = next(node.value for node in host.nodes if node.node_id == "n1")
    require(body == "hello", "the note body does not contain the requested text")
    require(all(action.node_id for action in host.actions), "used coordinates, not a node")
    return f"typed through an accessibility node in {len(host.actions)} action(s)"


def guide(ctx: Context) -> str:
    host = fake_desktop()
    script = [tool("host_click", node_id="n2"), finish("shown")]
    completed(
        ctx.session(HostActuator(host, ctx.policy), script, AutonomyMode.GUIDE).run("Show me Bold")
    )
    require(not host.actions, "guide mode acted on the desktop")
    require(len(host.overlays) == 1, "guide mode did not draw one overlay")
    return f"drew a {host.overlays[0].kind.value}, performed nothing"


def approval(ctx: Context) -> str:
    host = fake_desktop()
    script = [tool("host_click", node_id="n3"), finish("sent")]
    session = ctx.session(HostActuator(host, ctx.policy), script, AutonomyMode.ASK_RISKY)
    held = session.run("Send the note")
    require(held.approval_id is not None and not host.actions, "Send ran without approval")
    assert held.approval_id is not None
    completed(session.resolve_approval(held.approval_id, ApprovalDecision.ACCEPT))
    require(len(host.actions) == 1, "the approved click did not run exactly once")
    return "Send waited for approval, then ran once"


def excluded_app(ctx: Context) -> str:
    host = fake_desktop()
    host.activate("1Password")
    script = [tool("host_click", node_id="n2"), finish("blocked")]
    completed(
        ctx.session(HostActuator(host, ctx.policy), script, AutonomyMode.DRIVE).run("Click Bold")
    )
    require(not host.actions, "acted while an excluded app was active")
    require("capture_frame" not in host.calls, "captured while an excluded app was active")
    return "no capture and no action while 1Password was active"


def takeover(ctx: Context) -> str:
    host = fake_desktop()
    session = ctx.session(
        HostActuator(host, ctx.policy),
        [tool("host_click", node_id="n2"), finish("done")],
        AutonomyMode.DRIVE,
    )
    host.user_moves_mouse()
    held = session.run("Click Bold")
    require(held.hold_reason == "user_takeover" and not host.actions, "did not yield")
    host.user_stops()
    completed(session.resume())
    require(len(host.actions) == 1, "did not continue after the user let go")
    return "yielded to the user, then resumed"


def fixture_browser(ctx: Context) -> str:
    browser = BrowserSession()
    browser.start(str(SITE), timeout_seconds=30)
    workspace = create_workspace("livesmoke", ctx.workdir, [])
    actuator = ToolActuator(policy=ctx.policy, workspace=workspace, browser=browser)
    capabilities = {
        **dict.fromkeys(("browser", "browser_runtime", "browser_enabled"), True),
        "programmatic": True,
        "fixture_navigation": True,
        "public_internet": False,
    }
    session = ctx.session(
        actuator,
        PageReader([tool("browser_navigate", path="/metrics.html"), finish("")]),
        AutonomyMode.ASK_RISKY,
        model=True,
        capabilities=capabilities,
    )
    result = session.run(
        "Open /metrics.html on the fixture site and answer with the active site code shown there."
    )
    completed(result)
    visited = any(
        event.tool_id == "browser_navigate" and event.type.value == "step_completed" and event.ok
        for event in session.events
    )
    require(visited, "never opened the page")
    require(SITE_CODE in (result.answer or ""), "the answer does not contain the site code")
    require(browser.closed, "the browser was left running")
    return "read a fixture page and closed the browser"


Check = Callable[[Context], str]
CHECKS: tuple[tuple[str, Check, bool], ...] = (  # name, check, uses the selected model
    ("fast-path", fast_path, False),
    ("host-edit", host_edit, True),
    ("guide", guide, False),
    ("approval", approval, False),
    ("excluded-app", excluded_app, False),
    ("takeover", takeover, False),
    ("fixture-browser", fixture_browser, True),
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Offline smoke run of the live session.")
    parser.add_argument(
        "--provider",
        choices=("scripted", "ollama"),
        default=os.environ.get("VI_LIVE_SMOKE_PROVIDER") or "scripted",
    )
    parser.add_argument(
        "--require-browser", action="store_true", help="fail instead of skipping without Chromium"
    )
    args = parser.parse_args(argv)
    model: ModelProvider | None = None
    if args.provider != "scripted":  # The environment default bypasses argparse's choices.
        try:
            model = provider_from_settings(Settings(), provider_name=args.provider)
        except VirtualInsanityError as exc:
            print(f"live-smoke: {exc}", file=sys.stderr)
            return 2
    policy = load_policy().model_copy(update={"allow_host_desktop": True})
    counts = {"PASS": 0, "FAIL": 0, "SKIP": 0}
    browser = probe_browser()
    with tempfile.TemporaryDirectory(prefix="vi-live-smoke-") as scratch:
        context = Context(policy=policy, workdir=Path(scratch), model=model)
        for name, check, uses_model in CHECKS:
            source = args.provider if uses_model else "scripted"
            started = time.monotonic()
            if check is fixture_browser and not browser["operational"]:
                status = "FAIL" if args.require_browser else "SKIP"
                detail = "Chromium is not operational; run: uv run playwright install chromium"
            else:
                try:
                    status, detail = "PASS", check(context)
                except (SmokeError, VirtualInsanityError) as exc:
                    status, detail = "FAIL", str(exc)
            counts[status] += 1
            elapsed = time.monotonic() - started
            print(f"[{status}] {name} ({source}, {elapsed:.2f}s): {detail}")
    print(
        f"live-smoke: {counts['PASS']} passed, {counts['FAIL']} failed, {counts['SKIP']} skipped "
        f"(provider={args.provider}, host desktop=fake)"
    )
    return 1 if counts["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
