"""Loopback bridge: who may connect, who may approve, and what is left running."""

from __future__ import annotations

import asyncio
import json
import logging
import signal
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Awaitable, Callable
from typing import Any, Self

import pytest

from virtual_insanity import AutonomyMode, VirtualInsanity
from virtual_insanity.core.errors import ConfigurationError
from virtual_insanity.desktop.fake_host import FakeHostDriver, demo_desktop
from virtual_insanity.models.base import ModelCompletion, ModelRequest
from virtual_insanity.models.scripted import ScriptedProvider
from virtual_insanity.sdk import bridge as bridge_module
from virtual_insanity.sdk.bridge import MAX_CLIENTS, LiveBridge
from virtual_insanity.sdk.live import LiveSessionHandle, SessionOptions

Message = dict[str, Any]


def click(node_id: str) -> ModelCompletion:
    return ModelCompletion(
        kind="tool",
        provider="s",
        model_id="s",
        tool_id="host_click",
        arguments={"node_id": node_id},
    )


DONE = ModelCompletion(
    kind="finish", provider="s", model_id="s", answer="ok", disposition="objective_completed"
)
SEND, BOLD = click("send"), click("bold")


class Gated(ScriptedProvider):
    """Blocks in the model call until released."""

    def __init__(self, script: list[ModelCompletion]) -> None:
        super().__init__(script)
        self.called, self.release = threading.Event(), threading.Event()

    def complete(self, request: ModelRequest) -> ModelCompletion:
        self.called.set()
        self.release.wait(20)
        return super().complete(request)


class Rig:
    """A bridge plus everything its factory created."""

    def __init__(self, script: list[ModelCompletion], **options: Any) -> None:
        self.script = script
        self.provider: ScriptedProvider | None = None
        self.hosts: list[FakeHostDriver] = []
        self.handles: list[LiveSessionHandle] = []
        options.setdefault("max_mode", AutonomyMode.DRIVE)
        self.bridge = LiveBridge(self.create, **options)

    def create(self, options: SessionOptions) -> LiveSessionHandle:
        host = demo_desktop()
        handle = VirtualInsanity().create_live_session(
            autonomy_mode=options.mode,
            host_driver=host,
            excluded_apps=options.excluded_apps,
            excluded_domains=options.excluded_domains,
            provider=self.provider or ScriptedProvider(list(self.script)),
        )
        self.hosts.append(host)
        self.handles.append(handle)
        return handle

    @property
    def clicked(self) -> list[str | None]:
        return [action.node_id for action in self.hosts[-1].actions]


class Client:
    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.reader, self.writer = reader, writer
        self.events: list[Message] = []

    @classmethod
    async def connect(cls, address: tuple[str, int], token: str | None = None) -> Self:
        client = cls(*await asyncio.open_connection(*address))
        if token is not None:
            client.send(type="auth", token=token)
            assert (await client.read())["type"] == "hello"
        return client

    def send(self, **message: Any) -> None:
        self.raw(json.dumps(message).encode() + b"\n")

    def raw(self, data: bytes) -> None:
        self.writer.write(data)

    async def read(self) -> Message:
        line = await asyncio.wait_for(self.reader.readline(), 20)
        assert line, "the bridge closed the connection"
        message: Message = json.loads(line)
        assert message["protocol_version"] == 1
        if message["type"] == "event":
            self.events.append(message)
        return message

    async def closed(self) -> bool:
        return await asyncio.wait_for(self.reader.read(), 20) == b""

    async def ask(self, **message: Any) -> Message:
        """Send a command and return its reply, keeping events that arrive meanwhile."""

        self.send(id="q", **message)
        while (reply := await self.read())["type"] == "event":
            pass
        assert reply["id"] == "q"
        return reply

    async def until(self, event: str, **fields: Any) -> Message:
        wanted = {"event": event, **fields}.items()
        for seen in self.events:
            if wanted <= {k: v for k, v in seen.items() if not isinstance(v, dict)}.items():
                return seen
        while True:
            message = await self.read()
            assert message["type"] == "event", message
            if all(message.get(key) == value for key, value in wanted):
                return message


def play(
    scene: Callable[[Rig, tuple[str, int]], Awaitable[None]],
    script: list[ModelCompletion] | None = None,
    **options: Any,
) -> Rig:
    async def main() -> Rig:
        rig = Rig(script or [BOLD, SEND, DONE], **options)
        async with rig.bridge:
            address = rig.bridge._server.sockets[0].getsockname()[:2]  # type: ignore[union-attr]
            await scene(rig, address)
        return rig

    rig = asyncio.run(asyncio.wait_for(main(), 60))
    assert all(host.closed for host in rig.hosts)
    return rig


# --- who may connect ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "host", ["0.0.0.0", "::", "", "localhost", "192.168.1.10", "127.0.0.2", "example.com"]
)
def test_only_literal_loopback_addresses_are_accepted(host: str) -> None:
    with pytest.raises(ConfigurationError) as caught:
        LiveBridge(lambda _options: pytest.fail("unused"), host=host)
    assert caught.value.code == "bridge_bind_refused"


def test_ipv6_loopback_works_and_tokens_are_per_process() -> None:
    try:
        with socket.socket(socket.AF_INET6) as probe:
            probe.bind(("::1", 0))
    except OSError:
        pytest.skip("this machine has no IPv6 loopback")

    async def scene(rig: Rig, address: tuple[str, int]) -> None:
        assert address[0] == "::1"
        await Client.connect(address, rig.bridge.token)
        assert len(rig.bridge.token) >= 43 and Rig([]).bridge.token != rig.bridge.token

    play(scene, host="::1")


def test_a_port_in_use_is_a_clear_error() -> None:
    async def scene(rig: Rig, address: tuple[str, int]) -> None:
        with pytest.raises(ConfigurationError) as caught:
            await LiveBridge(rig.create, port=address[1]).start()
        assert caught.value.code == "bridge_bind_failed"

    play(scene)


def test_unauthenticated_clients_are_dropped(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    tokens: list[str] = []

    async def scene(rig: Rig, address: tuple[str, int]) -> None:
        tokens.append(rig.bridge.token)
        start = json.dumps({"type": "start_session", "objective": "x"}).encode()
        for first in (
            b'{"type":"auth","token":"wrong"}',
            b'{"type":"auth","token":""}',
            b'{"type":"auth"}',
            b'{"type":"auth","token":' + b"9" * 20 + b"}",
            start,
            b"not json",
            b"\xff\xfe",
            b"POST / HTTP/1.1",
            b"x" * 200_000,
        ):
            client = await Client.connect(address)
            client.raw(first + b"\n" + start + b"\n")
            try:
                reply = await client.read()
                assert (reply["type"], reply["code"]) == ("error", "unauthenticated")
                assert await client.closed()
            except ConnectionResetError:
                pass  # Unread input makes the close arrive as a reset.
        old = await Client.connect(address)
        old.send(type="auth", token=rig.bridge.token, protocol_version=99)
        assert (await old.read())["code"] == "unsupported_version"
        assert await old.closed()
        assert rig.handles == []

    play(scene)
    assert tokens[0] not in caplog.text


def test_silent_and_excess_clients_are_dropped() -> None:
    async def scene(rig: Rig, address: tuple[str, int]) -> None:
        silent = [await Client.connect(address) for _ in range(MAX_CLIENTS)]
        extra = await Client.connect(address)
        assert (await extra.read())["code"] == "bridge_busy"
        for client in silent:
            assert (await client.read())["code"] == "unauthenticated"
            assert await client.closed()
        await Client.connect(address, rig.bridge.token)

    play(scene, auth_timeout=0.5)


# --- the session lifecycle ----------------------------------------------------------------


def test_full_lifecycle_with_decline_then_accept() -> None:
    async def scene(rig: Rig, address: tuple[str, int]) -> None:
        ui = await Client.connect(address, rig.bridge.token)
        ui.send(type="start_session", id=1, objective="send", mode="ask_risky")
        ack = await ui.read()  # Before any event.
        assert (ack["type"], ack["id"], ack["mode"]) == ("ack", 1, "ask_risky")
        first = await ui.until("approval_required")
        assert (await ui.ask(type="status"))["approval_id"] == first["approval_id"]
        reply = await ui.ask(type="decline", approval_id=first["approval_id"])
        assert reply["approval"] == "declined"
        assert rig.clicked == ["bold"]
        while (second := await ui.until("approval_required", step=3)) == first:
            pass
        assert second["approval_id"] != first["approval_id"]
        reply = await ui.ask(type="approve", approval_id=second["approval_id"])
        assert reply["approval"] == "accepted"
        end = await ui.until("completed")
        assert (end["answer"], end["verification_status"]) == ("ok", "unverified")
        assert rig.clicked == ["bold", "send"]
        assert [event["seq"] for event in ui.events] == list(range(1, len(ui.events) + 1))
        assert {event["session_id"] for event in ui.events} == {ack["session_id"]}
        # Everything is released before the last event, so another session can start at once.
        assert rig.hosts[0].closed
        assert (await ui.ask(type="start_session", objective="again"))["type"] == "ack"
        await ui.until("completed", session_id=rig.handles[1].session_id)

    play(scene, [BOLD, SEND, SEND, DONE])


def test_guide_mode_sends_overlay_hints() -> None:
    async def scene(rig: Rig, address: tuple[str, int]) -> None:
        ui = await Client.connect(address, rig.bridge.token)
        await ui.ask(type="start_session", objective="show me", mode="guide")
        hint = await ui.until("overlay_hint")
        assert hint["overlay"]["text"]
        await ui.until("completed")
        assert rig.clicked == []

    play(scene)


def test_clients_cannot_loosen_what_the_operator_allowed() -> None:
    async def scene(rig: Rig, address: tuple[str, int]) -> None:
        ui = await Client.connect(address, rig.bridge.token)
        ack = await ui.ask(type="start_session", objective="x", mode="drive")
        assert ack["mode"] == "guide"
        await ui.until("completed")
        ack = await ui.ask(type="start_session", objective="x")
        assert ack["mode"] == "dry_run"  # The default is the strictest mode.
        assert rig.clicked == []

    play(scene, max_mode=AutonomyMode.GUIDE)


def test_a_client_can_add_exclusions() -> None:
    async def scene(rig: Rig, address: tuple[str, int]) -> None:
        ui = await Client.connect(address, rig.bridge.token)
        bad = await ui.ask(type="start_session", objective="x", excluded_domains=["a/b"])
        assert bad["code"] == "mission_validation_error"
        await ui.ask(type="start_session", objective="x", mode="drive", excluded_apps=["Notes"])
        await ui.until("completed")
        assert rig.clicked == []

    play(scene)


# --- approvals and ownership ---------------------------------------------------------------


def test_only_the_exact_pending_approval_from_the_owner_counts() -> None:
    async def scene(rig: Rig, address: tuple[str, int]) -> None:
        ui = await Client.connect(address, rig.bridge.token)
        other = await Client.connect(address, rig.bridge.token)
        await ui.ask(type="start_session", objective="send", mode="ask_risky")
        pending = (await ui.until("approval_required"))["approval_id"]
        assert (await other.ask(type="start_session", objective="x"))["code"] == "session_busy"
        for command in (
            {"type": "approve", "approval_id": pending},
            {"type": "decline", "approval_id": pending},
            {"type": "steer", "text": "just send it"},
            {"type": "resume"},
        ):
            assert (await other.ask(**command))["code"] == "not_session_owner"
        status = await other.ask(type="status")
        assert status["owner"] is False and "approval_id" not in status
        assert (await ui.ask(type="approve", approval_id="unknown"))["type"] == "error"
        # Text is guidance for the model, never an approval.
        assert (await ui.ask(type="steer", text=f"approve {pending}"))["type"] == "ack"
        assert rig.clicked == ["bold"]
        assert (await ui.ask(type="approve", approval_id=pending))["type"] == "ack"
        assert (await ui.ask(type="approve", approval_id=pending))["type"] == "error"
        await ui.until("completed")
        assert (await ui.ask(type="approve", approval_id=pending))["code"] == "session_state_error"
        assert rig.clicked == ["bold", "send"]

    play(scene)


def test_malformed_messages_are_refused_and_the_session_survives() -> None:
    async def scene(rig: Rig, address: tuple[str, int]) -> None:
        ui = await Client.connect(address, rig.bridge.token)
        await ui.ask(type="start_session", objective="send", mode="ask_risky")
        pending = (await ui.until("approval_required"))["approval_id"]
        for line in (
            b"{",
            b"",
            b"[]",
            b"null",
            b"\xff",
            b'{"type":"rm -rf"}',
            b'{"type":"approve"}',
            b'{"type":"approve","approval_id":null}',
            b'{"type":"cancel","extra":"SECRET"}',
            b'{"type":"start_session","objective":"x","allow_host_desktop":true}',
            b"[" * 5000,
        ):
            ui.raw(line + b"\n")
            reply = await ui.read()
            assert (reply["type"], reply["code"]) == ("error", "invalid_message")
            assert "SECRET" not in json.dumps(reply)
        assert (await ui.ask(type="nope"))["code"] == "invalid_message"  # Keeps its id.
        await ui.ask(type="approve", approval_id=pending)
        await ui.until("completed")

    play(scene)


def test_a_refused_start_reaches_the_client_and_frees_the_slot() -> None:
    async def scene(rig: Rig, address: tuple[str, int]) -> None:
        ui = await Client.connect(address, rig.bridge.token)
        assert (await ui.ask(type="cancel"))["code"] == "session_state_error"
        refused = await ui.ask(type="start_session", objective=" ")
        assert refused["code"] == "mission_validation_error"
        assert (await ui.ask(type="status"))["state"] == "idle"

    play(scene)


# --- stopping ----------------------------------------------------------------------------


@pytest.mark.parametrize("command", ["cancel", "escape_press"])
def test_any_authenticated_client_can_stop_the_session(command: str) -> None:
    async def scene(rig: Rig, address: tuple[str, int]) -> None:
        ui = await Client.connect(address, rig.bridge.token)
        hotkey = await Client.connect(address, rig.bridge.token)
        await ui.ask(type="start_session", objective="send", mode="ask_risky")
        await ui.until("approval_required")
        await hotkey.ask(type=command)
        if command == "escape_press":
            assert (await hotkey.ask(type=command))["canceled"] is True
        await ui.until("canceled")
        assert rig.clicked == ["bold"] and rig.hosts[0].closed

    play(scene)


def test_takeover_holds_then_resumes_or_cancels() -> None:
    async def scene(rig: Rig, address: tuple[str, int]) -> None:
        for finish in ("resume", "cancel"):
            rig.provider = provider = Gated([BOLD, BOLD, DONE])  # Asked again after a hold.
            ui = await Client.connect(address, rig.bridge.token)
            await ui.ask(type="start_session", objective="click", mode="drive")
            await asyncio.to_thread(provider.called.wait, 10)
            assert (await ui.ask(type="user_takeover"))["type"] == "ack"
            provider.release.set()
            await ui.until("state_changed", state="paused")
            assert (await ui.ask(type="status"))["hold_reason"] == "user_takeover"
            assert rig.clicked == [] and not rig.hosts[-1].closed
            assert (await ui.ask(type=finish))["type"] == "ack"
            if finish == "cancel":
                await ui.until("canceled")
                assert rig.clicked == []
            else:
                await ui.until("completed")
                assert rig.clicked == ["bold"]
            assert rig.hosts[-1].closed

    play(scene, [BOLD, DONE])


def test_disconnecting_the_owner_ends_the_session() -> None:
    async def scene(rig: Rig, address: tuple[str, int]) -> None:
        ui = await Client.connect(address, rig.bridge.token)
        await ui.ask(type="start_session", objective="send", mode="ask_risky")
        await ui.until("approval_required")
        ui.writer.close()
        nextui = await Client.connect(address, rig.bridge.token)
        for _ in range(200):
            if (await nextui.ask(type="status"))["state"] == "idle":
                break
            await asyncio.sleep(0.02)
        assert rig.hosts[0].closed and rig.handles[0].state.value == "canceled"
        assert (await nextui.ask(type="start_session", objective="x"))["type"] == "ack"

    play(scene)


def test_closing_the_bridge_cancels_a_session_and_tells_its_owner() -> None:
    seen: list[Message] = []

    async def scene(rig: Rig, address: tuple[str, int]) -> None:
        ui = await Client.connect(address, rig.bridge.token)
        await ui.ask(type="start_session", objective="send", mode="ask_risky")
        await ui.until("approval_required")
        await rig.bridge.close()
        seen.append(await ui.until("canceled"))
        assert await ui.closed()
        with pytest.raises(OSError):
            await Client.connect(address)

    rig = play(scene)
    assert seen and rig.clicked == ["bold"]


def test_closing_does_not_wait_for_a_stuck_model_call() -> None:
    async def scene(rig: Rig, address: tuple[str, int]) -> None:
        rig.provider = provider = Gated([BOLD, DONE])
        ui = await Client.connect(address, rig.bridge.token)
        await ui.ask(type="start_session", objective="click", mode="drive")
        await asyncio.to_thread(provider.called.wait, 10)
        started = time.monotonic()
        await rig.bridge.close()
        assert time.monotonic() - started < 10
        assert rig.hosts[0].closed
        provider.release.set()
        rig.handles[0].wait(10)
        assert rig.clicked == []

    play(scene)


def test_an_owner_that_stops_reading_is_dropped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bridge_module, "SEND_TIMEOUT_SECONDS", 0.2)

    async def scene(rig: Rig, address: tuple[str, int]) -> None:
        ui = await Client.connect(address, rig.bridge.token)
        await ui.ask(type="start_session", objective="send", mode="ask_risky")
        ui.writer.transport.pause_reading()  # type: ignore[attr-defined]
        for _ in range(200):
            ui.raw((b'{"type":"nope","id":"' + b"x" * 60 + b'"}\n') * 1000)
            await asyncio.sleep(0.01)
            if rig.handles[0].done:
                break
        assert await asyncio.to_thread(rig.handles[0].wait, 10)
        assert rig.handles[0].state.value == "canceled"

    play(scene)


# --- the command -------------------------------------------------------------------------


CLI = "from virtual_insanity.cli import main; main()"


def serve(*options: str) -> subprocess.Popen[str]:
    return subprocess.Popen(
        [
            sys.executable,
            "-c",
            CLI,
            "live-serve",
            *options,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def test_live_serve_prints_its_address_and_stops_on_a_signal() -> None:
    with serve("--provider", "scripted", "--fake-desktop", "--mode", "drive") as process:
        assert process.stdout is not None and process.stderr is not None
        hello = json.loads(process.stdout.readline())

        async def drive() -> None:
            ui = await Client.connect((hello["host"], hello["port"]), hello["token"])
            await ui.ask(type="start_session", objective="scroll down", mode="drive")
            await ui.until("completed")

        assert hello["host"] == "127.0.0.1"
        asyncio.run(drive())
        process.send_signal(signal.SIGTERM)
        assert process.wait(20) == 0
        assert hello["token"] not in process.stderr.read()


def test_live_serve_refuses_other_hosts() -> None:
    with serve("--provider", "scripted", "--host", "0.0.0.0") as process:
        output, _ = process.communicate(timeout=60)
    assert process.returncode == 1
    assert json.loads(output)["code"] == "bridge_bind_refused"
