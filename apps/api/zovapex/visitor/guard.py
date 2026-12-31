"""A local forward proxy that only connects to public internet addresses.

The browser and the HTTP client both reach the network through it, so one check covers pages,
redirects, scripts, images, frames and web sockets. The address is resolved here and the connection
is made to that same address: a name that changes its answer between check and use gains nothing.
"""

import asyncio
import ipaddress
import socket
from collections.abc import Mapping
from types import TracebackType
from typing import Self
from urllib.parse import urlsplit

PORTS = {80, 443}
MAX_HEAD = 65_536
CONNECT_TIMEOUT = 10
IDLE_TIMEOUT = 40
# Ranges Python calls global although they can carry an internal IPv4 address.
_TUNNELS = [
    ipaddress.ip_network(n) for n in ("64:ff9b::/96", "64:ff9b:1::/48", "2002::/16", "2001::/32")
]


class Blocked(Exception):
    """``code`` is a ProblemCode of the contract."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if ip.is_multicast or ip.is_reserved or ip.is_unspecified or not ip.is_global:
        return False
    return not any(ip in network for network in _TUNNELS if network.version == ip.version)


async def resolve(host: str, port: int) -> str:
    """The address to connect to. One private answer is enough to refuse the name."""
    if port not in PORTS:
        raise Blocked("unsafe", "This address uses a port that websites do not use.")
    try:
        answers = await asyncio.wait_for(
            asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM),
            CONNECT_TIMEOUT,
        )
    except socket.gaierror as error:
        if error.errno == socket.EAI_AGAIN:
            raise Blocked("unreachable", "The domain name could not be looked up.") from None
        raise Blocked("address", "This domain name does not exist.") from None
    except (TimeoutError, UnicodeError, OSError):
        raise Blocked("unreachable", "The domain name could not be looked up.") from None
    addresses = [str(answer[4][0]) for answer in answers]
    if not addresses or not all(map(is_public, addresses)):
        raise Blocked("unsafe", "This address is not on the public internet.")
    # Containers often have no IPv6 route, and a site reachable only over IPv6 is rare.
    return next((a for a in addresses if ":" not in a), addresses[0])


class Guard:
    """Use as an async context manager. ``url`` is the proxy address for one visit."""

    def __init__(self, *, max_bytes: int, test_hosts: Mapping[str, tuple[str, int]]) -> None:
        self.received = 0
        self._max_bytes = max_bytes
        # Automated tests only: names served by a local test website. See settings.py.
        self._test_hosts = test_hosts
        self._tasks: set[asyncio.Task[None]] = set()

    async def __aenter__(self) -> Self:
        self._server = await asyncio.start_server(self._accept, "127.0.0.1", 0, limit=MAX_HEAD)
        self.url = f"http://127.0.0.1:{self._server.sockets[0].getsockname()[1]}"
        return self

    async def __aexit__(
        self, _t: type[BaseException] | None, _e: BaseException | None, _b: TracebackType | None
    ) -> None:
        self._server.close()
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    async def connect(
        self, host: str, port: int
    ) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        host = host.lower().rstrip(".")
        if host in self._test_hosts and port in PORTS:
            address, target = self._test_hosts[host]
            if port == 443:
                raise Blocked("unreachable", "Nothing answers at this address.")
        else:
            address, target = await resolve(host, port), port
        try:
            return await asyncio.wait_for(asyncio.open_connection(address, target), CONNECT_TIMEOUT)
        except (OSError, TimeoutError):
            raise Blocked("unreachable", "Nothing answers at this address.") from None

    async def check(self, url: str) -> None:
        """Raise Blocked when the server of this URL cannot or must not be reached."""
        parts = urlsplit(url)
        _, writer = await self.connect(
            parts.hostname or "", parts.port or (443 if parts.scheme == "https" else 80)
        )
        writer.close()

    async def _accept(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.current_task()
        assert task is not None  # noqa: S101
        self._tasks.add(task)
        try:
            await self._serve(reader, writer)
        except (OSError, EOFError, ValueError, TimeoutError, asyncio.LimitOverrunError):
            pass
        finally:
            self._tasks.discard(task)
            writer.close()

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), IDLE_TIMEOUT)
        first, _, headers = head.partition(b"\r\n")
        method, target, version = first.decode("latin-1").split(" ")
        tunnel = method == "CONNECT"
        parts = urlsplit(f"//{target}" if tunnel else target)
        if not tunnel and parts.scheme != "http":
            raise ValueError("not a proxy request")
        try:
            upstream, sender = await self.connect(
                parts.hostname or "", parts.port or (443 if tunnel else 80)
            )
        except Blocked:
            writer.write(
                b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
            )
            await writer.drain()
            return
        try:
            if tunnel:
                writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
            else:
                # One request per connection, so every request passes the check above.
                path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
                kept = [
                    line
                    for line in headers.split(b"\r\n")
                    if line and not line.lower().startswith((b"connection:", b"proxy-"))
                ]
                lines = [f"{method} {path} {version}".encode("latin-1"), *kept]
                sender.write(b"\r\n".join([*lines, b"Connection: close", b"", b""]))
            relays = [
                asyncio.create_task(self._relay(reader, sender, count=False)),
                asyncio.create_task(self._relay(upstream, writer, count=True)),
            ]
            try:
                await asyncio.wait(relays, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for relay in relays:
                    relay.cancel()
                await asyncio.gather(*relays, return_exceptions=True)
        finally:
            sender.close()

    async def _relay(
        self, source: asyncio.StreamReader, target: asyncio.StreamWriter, *, count: bool
    ) -> None:
        while data := await asyncio.wait_for(source.read(65_536), IDLE_TIMEOUT):
            if count:
                self.received += len(data)
                if self.received > self._max_bytes:
                    return
            target.write(data)
            await target.drain()
