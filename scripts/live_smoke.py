#!/usr/bin/env python3
"""Offline smoke run of the live session over the real path an interface would use.

    make live-smoke
    VI_LIVE_SMOKE_PROVIDER=ollama VI_MODEL_ID=<installed tag> make live-smoke

Each check connects to the loopback bridge, which creates the session through the SDK. The
second form sends the two ``model`` checks to local Ollama; the rest stay scripted. The host
desktop is always the in-memory fake, so nothing on this machine is clicked. Times are
wall-clock for this run, not a benchmark.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import AsyncIterator, Callable, Coroutine
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evals.run_live_scripted import PageReader

from virtual_insanity import VirtualInsanity
from virtual_insanity.browser.runtime import probe_browser
from virtual_insanity.config import Settings
from virtual_insanity.core.errors import VirtualInsanityError
from virtual_insanity.desktop.fake_host import FakeHostDriver, demo_desktop
from virtual_insanity.execution.autonomy import AutonomyMode
from virtual_insanity.models.base import ModelCompletion, ModelProvider
from virtual_insanity.models.factory import provider_from_settings
from virtual_insanity.sdk.bridge import LiveBridge
from virtual_insanity.sdk.live import LiveSessionHandle, SessionOptions

SITE = ROOT / "evals/fixtures/browser/site"
SITE_CODE = "Northwind-42"  # Shown on the fixture page /metrics.html.
SESSION_SECONDS = 240.0
ENDINGS = ("completed", "failed", "canceled")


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


@dataclass
class Interface:
    """The bridge client an overlay or hotkey helper would be."""

    reader: asyncio.StreamReader
    writer: asyncio.StreamWriter
    events: list[dict[str, Any]] = field(default_factory=list)
    _seen: int = 0

    async def _read(self) -> dict[str, Any]:
        line = await asyncio.wait_for(self.reader.readline(), SESSION_SECONDS + 20)
        require(bool(line), "the bridge closed the connection")
        message: dict[str, Any] = json.loads(line)
        if message["type"] == "event":
            self.events.append(message)
        return message

    async def ask(self, **command: Any) -> dict[str, Any]:
        """Send one command and return its reply."""

        self.writer.write(json.dumps(command).encode() + b"\n")
        while (reply := await self._read())["type"] == "event":
            pass
        return reply

    async def start(self, objective: str, mode: AutonomyMode) -> None:
        reply = await self.ask(type="start_session", objective=objective, mode=mode.value)
        require(reply["type"] == "ack", f"start was refused: {reply.get('message')}")

    async def stop(self) -> dict[str, Any]:
        """The next event at which the session ends or waits for the operator."""

        while True:
            while self._seen < len(self.events):
                event = self.events[self._seen]
                self._seen += 1
                waiting = event["event"] == "approval_required" or event["state"] == "paused"
                if waiting or event["event"] in ENDINGS:
                    return event
            await self._read()

    async def complete(self) -> dict[str, Any]:
        event = await self.stop()
        detail = event.get("reason") or event.get("code") or ""
        require(event["event"] == "completed", f"ended {event['event']} {detail}".strip())
        return event


@dataclass
class Context:
    workdir: Path
    model: ModelProvider | None  # None means scripted.

    @asynccontextmanager
    async def connect(
        self,
        script: list[ModelCompletion],
        *,
        model: bool = False,
        browser: bool = False,
        answer_pattern: str = "",
        host: FakeHostDriver | None = None,
    ) -> AsyncIterator[Interface]:
        """SDK session factory, behind the bridge, behind an authenticated connection."""

        provider: ModelProvider = PageReader(script, answer_pattern)
        if model and self.model is not None:
            provider = self.model
        engine = VirtualInsanity(provider=provider, data_dir=self.workdir)

        def create(options: SessionOptions) -> LiveSessionHandle:
            return engine.create_live_session(
                autonomy_mode=options.mode,
                excluded_apps=options.excluded_apps,
                excluded_domains=options.excluded_domains,
                fixture_root=SITE if browser else None,
                host_driver=host,
                max_steps=8,
                timeout_seconds=SESSION_SECONDS,
            )

        async with LiveBridge(create, max_mode=AutonomyMode.DRIVE) as bridge:
            interface = Interface(*await asyncio.open_connection(*bridge.address))
            reply = await interface.ask(type="auth", token=bridge.token)
            require(reply["type"] == "hello", "the bridge refused its own token")
            yield interface
            require(host is None or host.closed, "the desktop was not released")


# --- checks ----------------------------------------------------------------------------


async def fast_path(ctx: Context) -> str:
    host = demo_desktop()
    async with ctx.connect([], host=host) as ui:
        await ui.start("scroll down", AutonomyMode.ASK_RISKY)
        await ui.complete()
    require(host.scroll_offset > 0, "the fake desktop did not scroll")
    return "scrolled with an empty model script, so no model call was possible"


async def host_edit(ctx: Context) -> str:
    host = demo_desktop()
    script = [tool("host_type", node_id="body", text="hello"), finish("typed")]
    async with ctx.connect(script, host=host, model=True) as ui:
        await ui.start(
            "Type exactly hello into the Note body text field, then finish.", AutonomyMode.ASK_RISKY
        )
        await ui.complete()
    body = next(node.value for node in host.nodes if node.node_id == "body")
    require(body == "hello", "the note body does not contain the requested text")
    require(all(action.node_id for action in host.actions), "used coordinates, not a node")
    return f"typed through an accessibility node in {len(host.actions)} action(s)"


async def guide(ctx: Context) -> str:
    host = demo_desktop()
    async with ctx.connect([tool("host_click", node_id="bold"), finish("shown")], host=host) as ui:
        await ui.start("Show me Bold", AutonomyMode.GUIDE)
        await ui.complete()
    hints = [event["overlay"] for event in ui.events if event["event"] == "overlay_hint"]
    require(not host.actions, "guide mode acted on the desktop")
    require(len(hints) == 1 and len(host.overlays) == 1, "guide mode did not send one overlay hint")
    return f"sent a {hints[0]['kind']} hint, performed nothing"


async def approval(ctx: Context) -> str:
    host = demo_desktop()
    send = tool("host_click", node_id="send")
    async with ctx.connect([send, send, finish("sent")], host=host) as ui:
        await ui.start("Send the note", AutonomyMode.ASK_RISKY)
        first = await ui.stop()
        require(first["event"] == "approval_required", "Send did not ask for approval")
        await ui.ask(type="decline", approval_id=first["approval_id"])
        second = await ui.stop()
        require(second["event"] == "approval_required", "Send did not ask again")
        require(not host.actions, "Send ran without approval")
        stale = await ui.ask(type="approve", approval_id=first["approval_id"])
        require(stale["type"] == "error", "a used approval id was accepted")
        await ui.ask(type="approve", approval_id=second["approval_id"])
        await ui.complete()
    require(len(host.actions) == 1, "the approved click did not run exactly once")
    return "Send was declined, asked again, then ran once"


async def excluded_app(ctx: Context) -> str:
    host = demo_desktop()
    host.activate("1Password")
    script = [tool("host_click", node_id="bold"), finish("blocked")]
    async with ctx.connect(script, host=host) as ui:
        await ui.start("Click Bold", AutonomyMode.DRIVE)
        await ui.complete()
    require(not host.actions, "acted while an excluded app was active")
    require("capture_frame" not in host.calls, "captured while an excluded app was active")
    return "no capture and no action while 1Password was active"


async def takeover(ctx: Context) -> str:
    host = demo_desktop()
    host.user_moves_mouse()
    script = [tool("host_click", node_id="bold"), finish("done")]
    async with ctx.connect(script, host=host) as ui:
        await ui.start("Click Bold", AutonomyMode.DRIVE)
        held = await ui.stop()
        require(held.get("reason") == "user_takeover" and not host.actions, "did not yield")
        host.user_stops()
        await ui.ask(type="resume")
        await ui.complete()
    require(len(host.actions) == 1, "did not continue after the user let go")
    return "yielded to the user, then resumed"


async def bridge_guard(ctx: Context) -> str:
    host = demo_desktop()
    async with ctx.connect([tool("host_click", node_id="send")], host=host) as ui:
        await ui.start("Send the note", AutonomyMode.ASK_RISKY)
        await ui.stop()
        intruder = Interface(*await asyncio.open_connection(*ui.writer.get_extra_info("peername")))
        reply = await intruder.ask(type="auth", token="wrong")
        require(reply.get("code") == "unauthenticated", "a wrong token was accepted")
        ui.writer.close()  # The interface crashes while an approval is pending.
        for _ in range(200):
            if host.closed:
                break
            await asyncio.sleep(0.02)
    require(not host.actions, "acted after the interface disconnected")
    return "refused a wrong token; a lost connection canceled the session"


async def command_line(ctx: Context) -> str:
    script = ctx.workdir / "cli.jsonl"
    steps = [tool("host_click", node_id="send"), finish("not sent")]
    script.write_text("\n".join(step.model_dump_json() for step in steps), encoding="utf-8")
    command = [
        *(sys.executable, "-c", "from virtual_insanity.cli import main; main()"),
        *("live", "Send the note", "--provider", "scripted", "--script", str(script)),
        *("--fake-desktop", "--mode", "ask_risky", "--json-events"),
    ]
    done = await asyncio.to_thread(
        subprocess.run,
        command,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=60,
    )
    require(done.returncode == 0, f"vi-agent live exited {done.returncode}")
    result = json.loads(done.stdout.splitlines()[-1])
    require(result["auto_declined"] == 1, "a risky action was not declined")
    return "vi-agent live declined a risky action with nobody present"


async def fixture_browser(ctx: Context) -> str:
    script = [tool("browser_navigate", path="/metrics.html"), finish("")]
    async with ctx.connect(
        script, model=True, browser=True, answer_pattern=r"Active site code:\s*(\S+)"
    ) as ui:
        await ui.start(
            "Open /metrics.html on the fixture site and answer with the active site code shown "
            "there.",
            AutonomyMode.ASK_RISKY,
        )
        end = await ui.complete()
    visited = any(
        step.get("tool_id") == "browser_navigate"
        and step["event"] == "step_completed"
        and step["ok"]
        for step in ui.events
    )
    require(visited, "never opened the page")
    require(SITE_CODE in end.get("answer", ""), "the answer does not contain the site code")
    return "read a fixture page in Chromium"


Check = Callable[[Context], Coroutine[Any, Any, str]]
CHECKS: tuple[tuple[str, Check, bool], ...] = (  # name, check, uses the selected model
    ("fast-path", fast_path, False),
    ("host-edit", host_edit, True),
    ("guide", guide, False),
    ("approval", approval, False),
    ("excluded-app", excluded_app, False),
    ("takeover", takeover, False),
    ("bridge-guard", bridge_guard, False),
    ("command-line", command_line, False),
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
    counts = {"PASS": 0, "FAIL": 0, "SKIP": 0}
    browser = probe_browser()
    with tempfile.TemporaryDirectory(prefix="vi-live-smoke-") as scratch:
        context = Context(workdir=Path(scratch), model=model)
        for name, check, uses_model in CHECKS:
            source = args.provider if uses_model else "scripted"
            started = time.monotonic()
            if check is fixture_browser and not browser["operational"]:
                status = "FAIL" if args.require_browser else "SKIP"
                detail = "Chromium is not operational; run: uv run playwright install chromium"
            else:
                try:
                    status, detail = "PASS", asyncio.run(check(context))
                except (SmokeError, VirtualInsanityError, OSError, TimeoutError) as exc:
                    status, detail = "FAIL", str(exc) or type(exc).__name__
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
