"""Loopback control bridge: lets a local interface drive one live session at a time.

Newline-delimited JSON over TCP, one object per line in each direction. The first line from a
client must authenticate with the token made for this process. See ``docs/SDK.md``.

This is a transport. Policy, approvals, and orchestration stay in the live session.
"""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from types import TracebackType
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, RootModel, StringConstraints, ValidationError

from virtual_insanity.core.errors import ConfigurationError, VirtualInsanityError
from virtual_insanity.core.live_session import TERMINAL_STATES, LiveEvent
from virtual_insanity.execution.autonomy import AutonomyMode, stricter_mode
from virtual_insanity.sdk.live import LiveSessionHandle, SessionFactory, SessionOptions

PROTOCOL_VERSION = 1
LOOPBACK_HOSTS = ("127.0.0.1", "::1")
MAX_LINE_BYTES = 64 * 1024
MAX_CLIENTS = 8
SEND_TIMEOUT_SECONDS = 5.0

logger = logging.getLogger(__name__)

# --- protocol ----------------------------------------------------------------------------

MessageId = Annotated[str, StringConstraints(max_length=64)] | int
ShortText = Annotated[str, StringConstraints(min_length=1, max_length=256)]
Exclusions = Annotated[list[ShortText], Field(max_length=64)]


class _Message(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    id: MessageId | None = None


class Auth(_Message):
    type: Literal["auth"]
    token: str
    protocol_version: int = PROTOCOL_VERSION


class StartSession(_Message):
    """A client may ask for less than the operator allowed, never more."""

    type: Literal["start_session"]
    objective: str
    mode: Annotated[AutonomyMode, Field(strict=False)] = AutonomyMode.DRY_RUN
    excluded_apps: Exclusions = []
    excluded_domains: Exclusions = []


class Steer(_Message):
    type: Literal["steer"]
    text: str


class Approve(_Message):
    type: Literal["approve"]
    approval_id: ShortText


class Decline(_Message):
    type: Literal["decline"]
    approval_id: ShortText


class Resume(_Message):
    type: Literal["resume"]


class Cancel(_Message):
    type: Literal["cancel"]


class EscapePress(_Message):
    type: Literal["escape_press"]


class UserTakeover(_Message):
    type: Literal["user_takeover"]


class Status(_Message):
    type: Literal["status"]


Command = (
    StartSession | Steer | Approve | Decline | Resume | Cancel | EscapePress | UserTakeover | Status
)


class _AnyCommand(RootModel[Annotated[Command, Field(discriminator="type")]]):
    """One line from an authenticated client."""


class _Identified(BaseModel):
    model_config = ConfigDict(strict=True)

    id: MessageId | None = None


# Anyone holding the token may stop the session. Everything else belongs to its owner.
_OPEN_TO_ALL = (Cancel, EscapePress, UserTakeover, Status)


# --- server ------------------------------------------------------------------------------


@dataclass(eq=False)
class _Client:
    writer: asyncio.StreamWriter
    authenticated: bool = False


@dataclass(eq=False)
class _Active:
    handle: LiveSessionHandle
    owner: _Client
    inbox: asyncio.Queue[LiveEvent | BaseException | None] = field(default_factory=asyncio.Queue)
    forwarder: asyncio.Task[None] | None = None
    released: asyncio.Task[None] | None = None


class LiveBridge:
    """Serves ``factory`` sessions to authenticated clients on this machine.

    ``max_mode`` is a ceiling: clients can only ask for the same mode or a stricter one.
    ``factory`` runs on the event loop, so it must not block or launch anything.
    """

    def __init__(
        self,
        factory: SessionFactory,
        *,
        host: str = "127.0.0.1",
        port: int = 0,
        max_mode: AutonomyMode = AutonomyMode.DRY_RUN,
        auth_timeout: float = 5.0,
    ) -> None:
        # Names are refused too: "localhost" can be pointed elsewhere.
        if host not in LOOPBACK_HOSTS:
            raise ConfigurationError(
                f"the bridge only binds to {' or '.join(LOOPBACK_HOSTS)}",
                code="bridge_bind_refused",
            )
        self._factory = factory
        self._host = host
        self._port = port
        self._max_mode = max_mode
        self._auth_timeout = auth_timeout
        self._token = secrets.token_urlsafe(32)
        self._server: asyncio.Server | None = None
        self._clients: dict[asyncio.Task[None], _Client] = {}
        self._active: _Active | None = None
        self._closing = False

    @property
    def token(self) -> str:
        """Secret for this process. Hand it to the local interface; never log it."""

        return self._token

    @property
    def address(self) -> tuple[str, int]:
        """Where the bridge is listening."""

        if self._server is None or not self._server.sockets:
            raise ConfigurationError("the bridge is not listening")
        host, port = self._server.sockets[0].getsockname()[:2]
        return str(host), int(port)

    async def __aenter__(self) -> Self:
        await self.start()
        return self

    async def __aexit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        await self.close()

    async def start(self) -> tuple[str, int]:
        """Listen and return the bound address."""

        if self._server is not None or self._closing:
            raise ConfigurationError("the bridge can only be started once")
        try:
            self._server = await asyncio.start_server(
                self._serve, self._host, self._port, limit=MAX_LINE_BYTES
            )
        except (OSError, OverflowError) as exc:
            raise ConfigurationError(
                f"cannot listen on {self._host} port {self._port}", code="bridge_bind_failed"
            ) from exc
        return self.address

    async def close(self) -> None:
        """Stop listening, cancel the active session, and disconnect everyone."""

        if self._closing:
            return
        self._closing = True
        if self._server is not None:
            self._server.close()
        if (active := self._active) is not None:
            await self._end(active)
            if active.forwarder is not None:  # Lets the owner see the final event.
                await asyncio.wait([active.forwarder], timeout=SEND_TIMEOUT_SECONDS)
        tasks = list(self._clients)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if self._server is not None:
            await self._server.wait_closed()

    # --- one client ------------------------------------------------------------------------

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.current_task()
        assert task is not None
        client = _Client(writer)
        accepted = not self._closing and len(self._clients) < MAX_CLIENTS
        self._clients[task] = client
        try:
            if not accepted:
                await self._error(client, None, "bridge_busy", "too many connections")
            elif await self._authenticate(client, reader):
                await self._commands(client, reader)
        except asyncio.CancelledError:
            # Only ``close`` cancels this task. Ending normally keeps asyncio from logging it.
            if not self._closing:
                raise
        except (ConnectionError, TimeoutError) as exc:
            logger.info("bridge client dropped: %s", type(exc).__name__)
        finally:
            active = self._active
            if active is not None and active.owner is client:
                # Nobody is left to approve or watch, so the session must not carry on.
                await self._end(active)
            writer.close()
            self._clients.pop(task, None)

    async def _authenticate(self, client: _Client, reader: asyncio.StreamReader) -> bool:
        try:
            line = await asyncio.wait_for(reader.readline(), self._auth_timeout)
            message = Auth.model_validate_json(line)
        except (TimeoutError, ValueError):  # Too slow, too long, or not an auth message.
            message = None
        if message is None or not secrets.compare_digest(
            message.token.encode(errors="replace"), self._token.encode()
        ):
            await self._error(client, None, "unauthenticated", "authentication failed")
            return False
        if message.protocol_version != PROTOCOL_VERSION:
            await self._error(
                client,
                message.id,
                "unsupported_version",
                f"this bridge speaks protocol version {PROTOCOL_VERSION}",
            )
            return False
        client.authenticated = True
        hello = {"type": "hello", "id": message.id, "max_mode": self._max_mode.value}
        await self._send(client, hello)
        return True

    async def _commands(self, client: _Client, reader: asyncio.StreamReader) -> None:
        while True:
            try:
                line = await reader.readline()
            except ValueError:
                await self._error(client, None, "message_too_long", "message is too long")
                return
            if not line:
                return
            try:
                command = _AnyCommand.model_validate_json(line).root
            except ValidationError:
                await self._error(
                    client, _id_of(line), "invalid_message", "malformed or unknown message"
                )
                continue
            try:
                reply = await self._run(client, command)
            except VirtualInsanityError as exc:
                await self._error(client, command.id, exc.code, str(exc))
                continue
            if reply is not None:
                await self._send(client, {"type": "ack", "id": command.id, **reply})

    # --- commands --------------------------------------------------------------------------

    async def _run(self, client: _Client, command: Command) -> dict[str, Any] | None:
        if isinstance(command, StartSession):
            await self._start_session(client, command)
            return None  # Acknowledged there, ahead of the first event.
        active = self._active
        if isinstance(command, Status):
            return _status(active, client)
        if active is None:
            raise VirtualInsanityError("no session is running", code="session_state_error")
        if active.owner is not client and not isinstance(command, _OPEN_TO_ALL):
            raise VirtualInsanityError(
                "only the connection that started the session may do that", code="not_session_owner"
            )
        # Handle calls can close a browser, so they stay off the event loop.
        return await asyncio.to_thread(_apply, active.handle, command)

    async def _start_session(self, client: _Client, command: StartSession) -> None:
        if self._closing:
            raise VirtualInsanityError("the bridge is closing", code="session_state_error")
        if self._active is not None:
            raise VirtualInsanityError("a session is already running", code="session_busy")
        handle = self._factory(
            SessionOptions(
                mode=stricter_mode(self._max_mode, command.mode),
                excluded_apps=tuple(command.excluded_apps),
                excluded_domains=tuple(command.excluded_domains),
            )
        )
        try:
            handle.start(command.objective)
        except VirtualInsanityError:
            handle.close()
            raise
        active = self._active = _Active(handle, client)
        active.forwarder = asyncio.create_task(self._forward(active))
        loop = asyncio.get_running_loop()

        def deliver(item: LiveEvent | BaseException | None) -> None:
            loop.call_soon_threadsafe(active.inbox.put_nowait, item)

        # The acknowledgement is written before this coroutine yields, so it precedes events.
        threading.Thread(
            target=_pump, args=(handle, deliver), name="vi-live-bridge", daemon=True
        ).start()
        await self._send(
            client,
            {
                "type": "ack",
                "id": command.id,
                "session_id": handle.session_id,
                "mode": handle.mode.value,
            },
        )

    async def _forward(self, active: _Active) -> None:
        """Send the session's events to its owner, in order, until the last one."""

        while (item := await active.inbox.get()) is not None:
            if isinstance(item, BaseException):
                logger.error("live session failed: %s", type(item).__name__)
                await self._deliver(
                    active,
                    {
                        "type": "error",
                        "id": None,
                        "code": "session_error",
                        "message": "the session stopped unexpectedly",
                    },
                )
                break
            if item.type.value in TERMINAL_STATES:
                # Release first, so a client may start again as soon as it sees the end.
                await self._end(active)
            await self._deliver(active, _event(item))
        await self._end(active)

    async def _deliver(self, active: _Active, message: dict[str, Any]) -> None:
        try:
            await self._send(active.owner, message)
        except (ConnectionError, TimeoutError) as exc:
            # Closing the connection ends its command loop, which ends the session.
            logger.info("bridge owner dropped: %s", type(exc).__name__)
            active.owner.writer.close()

    async def _end(self, active: _Active) -> None:
        """Close once, however many paths notice the end. A stuck call costs one grace period."""

        if active.released is None:
            active.released = asyncio.create_task(asyncio.to_thread(active.handle.close))
        await asyncio.shield(active.released)
        if self._active is active:
            self._active = None

    # --- output ----------------------------------------------------------------------------

    async def _error(
        self, client: _Client, message_id: str | int | None, code: str, message: str
    ) -> None:
        await self._send(
            client, {"type": "error", "id": message_id, "code": code, "message": message}
        )

    async def _send(self, client: _Client, message: dict[str, Any]) -> None:
        if client.writer.is_closing():
            return
        line = json.dumps({"protocol_version": PROTOCOL_VERSION, **message})
        client.writer.write(line.encode() + b"\n")
        await asyncio.wait_for(client.writer.drain(), SEND_TIMEOUT_SECONDS)


def _pump(
    handle: LiveSessionHandle, deliver: Callable[[LiveEvent | BaseException | None], None]
) -> None:
    """Runs on its own thread: waits for events and hands them to the event loop."""

    try:
        for event in handle.events():
            deliver(event)
        deliver(None)
    except BaseException as exc:
        try:
            deliver(exc)
        except RuntimeError:
            logger.info("bridge loop closed before the session's last event")


def _apply(handle: LiveSessionHandle, command: Command) -> dict[str, Any]:
    match command:
        case Steer():
            fast = handle.submit_input(command.text)
            return {"fast_command": None if fast is None else fast.value}
        case Approve():
            return {"approval": handle.approve(command.approval_id).value}
        case Decline():
            return {"approval": handle.decline(command.approval_id).value}
        case Resume():
            handle.resume()
        case Cancel():
            handle.cancel()
        case EscapePress():
            return {"canceled": handle.register_escape_press()}
        case UserTakeover():
            handle.user_takeover()
    return {}


def _status(active: _Active | None, client: _Client) -> dict[str, Any]:
    if active is None:
        return {"state": "idle", "session_id": None}
    result = active.handle.result()
    status = {
        "state": result.state.value,
        "session_id": result.session_id,
        "mode": active.handle.mode.value,
        "steps": result.steps,
        "hold_reason": result.hold_reason,
        "owner": active.owner is client,
    }
    if active.owner is client:
        status["approval_id"] = result.approval_id
    return status


def _event(event: LiveEvent) -> dict[str, Any]:
    body = event.model_dump(mode="json", exclude_none=True)
    message = {"type": "event", "event": body.pop("type"), "seq": body.pop("sequence"), **body}
    if message["event"] == "completed":
        message["verification_status"] = "unverified"
    return message


def _id_of(line: bytes) -> str | int | None:
    """The id of a rejected message, when there is a usable one."""

    try:
        return _Identified.model_validate_json(line).id
    except ValidationError:
        return None


__all__ = ["LOOPBACK_HOSTS", "PROTOCOL_VERSION", "LiveBridge"]
