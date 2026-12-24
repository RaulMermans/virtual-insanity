"""How a browser session obtains its Chromium. Validated before anything is launched.

Every mode keeps the fixture-origin network boundary. Attaching to a real browser
does not authorize the open internet.
"""

from __future__ import annotations

import http.client
import json
import os
import socket
from enum import StrEnum
from pathlib import Path
from typing import Self
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, model_validator

from virtual_insanity.core.errors import UnsupportedExecutionError

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
MAX_CDP_RESPONSE_BYTES = 65_536
# Headed Chromium writes the first; the headless shell writes only the others.
_PROFILE_MARKERS = ("Local State", "Default/Cookies", "Default/Preferences")
_DEFAULT_PROFILE_DIRS = (
    ".config/google-chrome",
    ".config/google-chrome-beta",
    ".config/chromium",
    ".config/microsoft-edge",
    ".config/BraveSoftware/Brave-Browser",
    "Library/Application Support/Google/Chrome",
    "Library/Application Support/Chromium",
    "Library/Application Support/Microsoft Edge",
    "Library/Application Support/BraveSoftware/Brave-Browser",
    "AppData/Local/Google/Chrome/User Data",
    "AppData/Local/Chromium/User Data",
    "AppData/Local/Microsoft/Edge/User Data",
    "AppData/Local/BraveSoftware/Brave-Browser/User Data",
)


class AttachmentMode(StrEnum):
    ISOLATED = "isolated"
    PERSISTENT_PROFILE = "persistent_profile"
    CDP_ATTACH = "cdp_attach"


class BrowserAttachment(BaseModel):
    """Operator configuration. Never built from model output or page content."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    mode: AttachmentMode = AttachmentMode.ISOLATED
    user_data_dir: Path | None = None
    cdp_endpoint: str | None = Field(default=None, max_length=512)
    allow_remote_cdp: bool = False
    cdp_timeout_seconds: float = Field(default=5.0, gt=0, le=30.0)
    headless: bool = True

    @model_validator(mode="after")
    def options_match_mode(self) -> Self:
        if (self.user_data_dir is not None) != (self.mode is AttachmentMode.PERSISTENT_PROFILE):
            raise ValueError("user_data_dir is required by, and only valid in, persistent_profile")
        if (self.cdp_endpoint is not None) != (self.mode is AttachmentMode.CDP_ATTACH):
            raise ValueError("cdp_endpoint is required by, and only valid in, cdp_attach")
        if self.allow_remote_cdp and self.mode is not AttachmentMode.CDP_ATTACH:
            raise ValueError("allow_remote_cdp is only valid in cdp_attach")
        return self


def _profile_error(message: str) -> UnsupportedExecutionError:
    return UnsupportedExecutionError(message, code="browser_profile_rejected")


def validate_user_data_dir(raw: Path) -> Path:
    """Accept a dedicated profile directory; refuse anything that could hold other data."""

    path = raw.expanduser()
    if not path.is_absolute():
        raise _profile_error("user_data_dir must be an absolute path")
    if path.is_symlink():
        raise _profile_error("user_data_dir must not be a symlink")
    resolved = path.resolve()
    home = Path.home().resolve()
    if resolved == home or resolved in home.parents:
        raise _profile_error("user_data_dir must be a dedicated directory, not home or a parent")
    for relative in _DEFAULT_PROFILE_DIRS:
        default = home / relative
        if resolved == default or default in resolved.parents:
            raise _profile_error(
                "user_data_dir is the default profile of an installed browser; "
                "use a separate directory, or cdp_attach for a running browser"
            )
    if not resolved.exists():
        if not resolved.parent.is_dir():
            raise _profile_error("the parent of user_data_dir does not exist")
        return resolved
    if not resolved.is_dir():
        raise _profile_error("user_data_dir is not a directory")
    if not os.access(resolved, os.R_OK | os.W_OK | os.X_OK):
        raise _profile_error("user_data_dir is not readable and writable")
    is_profile = any((resolved / marker).is_file() for marker in _PROFILE_MARKERS)
    if any(resolved.iterdir()) and not is_profile:
        raise _profile_error(
            "user_data_dir is not empty and is not a Chromium profile; choose an empty directory"
        )
    return resolved


def validate_cdp_endpoint(endpoint: str, *, allow_remote: bool = False) -> str:
    """Return the endpoint if its scheme, host, and port are acceptable."""

    def reject(message: str) -> UnsupportedExecutionError:
        return UnsupportedExecutionError(message, code="cdp_endpoint_rejected")

    text = endpoint.strip()
    try:
        parsed = urlsplit(text)
        host, port = parsed.hostname, parsed.port
    except ValueError as exc:
        raise reject("CDP endpoint is not a valid URL") from exc
    if parsed.scheme not in {"http", "https", "ws", "wss"}:
        raise reject("CDP endpoint must use http, https, ws, or wss")
    if parsed.username is not None or parsed.password is not None:
        raise reject("CDP endpoint must not contain credentials")
    if not host or port is None:
        raise reject("CDP endpoint needs an explicit host and port, e.g. http://127.0.0.1:9222")
    if host.lower() not in LOOPBACK_HOSTS and not allow_remote:
        raise reject(
            "CDP endpoint is not loopback. A CDP port gives full control of the browser; "
            "set allow_remote_cdp=True only for a host you control"
        )
    return text


def resolve_cdp_endpoint(attachment: BrowserAttachment) -> str:
    """Check that a CDP browser is listening and return the URL to connect to."""

    endpoint = validate_cdp_endpoint(
        str(attachment.cdp_endpoint or ""), allow_remote=attachment.allow_remote_cdp
    )
    parsed = urlsplit(endpoint)
    host, port = str(parsed.hostname), int(parsed.port or 0)
    timeout = attachment.cdp_timeout_seconds
    unreachable = UnsupportedExecutionError(
        f"no CDP browser is listening on port {port}. Start Chromium with "
        f"--remote-debugging-port={port} and a separate --user-data-dir, then retry",
        code="cdp_unreachable",
    )
    if parsed.scheme in {"ws", "wss"}:
        try:
            socket.create_connection((host, port), timeout=timeout).close()
        except OSError as exc:
            raise unreachable from exc
        return endpoint
    # http.client ignores proxy settings and does not follow redirects.
    factory = (
        http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
    )
    connection = factory(host, port, timeout=timeout)
    try:
        connection.request("GET", "/json/version")
        response = connection.getresponse()
        body = response.read(MAX_CDP_RESPONSE_BYTES)
        payload = json.loads(body) if response.status == 200 else None
    except OSError as exc:
        raise unreachable from exc
    except (http.client.HTTPException, ValueError):
        payload = None
    finally:
        connection.close()
    target = payload.get("webSocketDebuggerUrl") if isinstance(payload, dict) else None
    if not isinstance(target, str):
        raise UnsupportedExecutionError(
            f"port {port} is open but does not answer as a CDP browser", code="cdp_unreachable"
        )
    # The advertised socket must obey the same host rule as the configured endpoint.
    return validate_cdp_endpoint(target, allow_remote=attachment.allow_remote_cdp)
