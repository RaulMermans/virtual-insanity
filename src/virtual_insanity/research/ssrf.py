"""Validate the actual connection destination, not only the original URL."""

from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import urlparse

from virtual_insanity.core.errors import ToolError

ALLOWED_SCHEMES = frozenset({"http", "https"})
ALLOWED_PORTS = {80, 443}
BLOCKED_HOSTS = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "metadata.google.internal",
        "metadata",
        "instance-data",
        "kubernetes",
        "internal",
    }
)
BLOCKED_HOST_SUFFIXES = (".internal", ".local", ".localhost", ".lan", ".home")
MAX_REDIRECTS = 3


@dataclass(frozen=True)
class Destination:
    url: str
    scheme: str
    hostname: str
    port: int
    ip: str
    path: str


def _reject(message: str, code: str = "network_blocked") -> None:
    raise ToolError(message, code=code)


def hostname_blocked(hostname: str) -> bool:
    host = hostname.strip(".").lower()
    if host in BLOCKED_HOSTS:
        return True
    return any(host.endswith(suffix) for suffix in BLOCKED_HOST_SUFFIXES)


def ip_is_public(raw: str) -> bool:
    try:
        address = ipaddress.ip_address(raw)
    except ValueError:
        return False
    return bool(address.is_global and not address.is_multicast)


def parse_url(url: str) -> tuple[str, str, int, str]:
    if not url or len(url) > 2048:
        _reject("url is missing or too long")
    parsed = urlparse(url)
    if parsed.scheme.lower() not in ALLOWED_SCHEMES:
        _reject("protocol is not allowed")
    if parsed.username or parsed.password:
        _reject("credential-bearing urls are blocked")
    host = parsed.hostname
    if host is None:
        _reject("url host is missing")
    hostname = str(host).lower()
    if hostname_blocked(hostname):
        _reject("host is not allowed")
    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        pass
    else:
        if not ip_is_public(hostname):
            _reject("literal address is not public")
    scheme = parsed.scheme.lower()
    port = parsed.port or (443 if scheme == "https" else 80)
    if port not in ALLOWED_PORTS:
        _reject("port is not allowed")
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"
    if parsed.fragment:
        _reject("url fragments are not used for retrieval")
    return scheme, hostname, port, path


def resolve_destination(url: str) -> Destination:
    scheme, hostname, port, path = parse_url(url)
    try:
        infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        _reject(f"dns resolution failed: {exc}")
    addresses: list[str] = []
    for info in infos:
        sockaddr = info[4]
        if not sockaddr:
            continue
        ip = str(sockaddr[0])
        if ip not in addresses:
            addresses.append(ip)
    if not addresses:
        _reject("dns resolution produced no addresses")
    for ip in addresses:
        if not ip_is_public(ip):
            _reject("resolved address is not public")
    chosen = addresses[0]
    rebuilt = f"{scheme}://{hostname}:{port}{path}"
    return Destination(
        url=rebuilt,
        scheme=scheme,
        hostname=hostname,
        port=port,
        ip=chosen,
        path=path,
    )
