"""asyncio control-port connection (same flows as the blocking one)."""

import asyncio
from collections.abc import Generator, Iterable, Mapping
from typing import Self, TypeVar

from ..exceptions import ControlSocketError
from . import _protocol as proto
from ._sync import DEFAULT_TIMEOUT

_T = TypeVar("_T")


class AsyncController:
    """
    An asyncio connection to Tor's control port.

    Example:
        >>> async with await AsyncController.from_port(port=9051) as controller:
        ...     await controller.authenticate()
        ...     await controller.signal("NEWNYM")
    """

    def __init__(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        timeout: float | None = DEFAULT_TIMEOUT,
    ) -> None:
        self._reader = reader
        self._writer = writer
        self._timeout = timeout
        self._parser = proto.ReplyParser()
        self._lock = asyncio.Lock()
        self._closed = False

    @classmethod
    async def from_port(
        cls,
        address: str = "127.0.0.1",
        port: int = 9051,
        timeout: float | None = DEFAULT_TIMEOUT,
    ) -> Self:
        """Connect to a control port; ``timeout`` bounds connect and every reply."""
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(address, port, limit=proto.MAX_LINE),
                timeout,
            )
        except (OSError, TimeoutError) as error:
            raise ControlSocketError(
                f"Cannot connect to Tor's control port {address}:{port}: {error}"
            ) from error
        return cls(reader, writer, timeout)

    @classmethod
    async def from_socket(
        cls, path: str, timeout: float | None = DEFAULT_TIMEOUT
    ) -> Self:
        """Connect to a control Unix socket (Tor's ``ControlSocket`` option)."""
        if not hasattr(asyncio, "open_unix_connection"):
            raise ControlSocketError("Unix sockets are not available on this system")
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_unix_connection(path, limit=proto.MAX_LINE),
                timeout,
            )
        except (OSError, TimeoutError) as error:
            raise ControlSocketError(
                f"Cannot connect to Tor's control socket {path}: {error}"
            ) from error
        return cls(reader, writer, timeout)

    # -- transport -----------------------------------------------------------

    async def _readline(self) -> bytes:
        try:
            return await self._reader.readline()
        except ValueError as error:  # line over the stream limit
            raise ControlSocketError("Control reply line too long") from error

    async def _exchange(self, command: str) -> proto.Reply:
        if self._closed:
            raise ControlSocketError("Control connection is closed")
        try:
            self._writer.write(command.encode() + b"\r\n")
            await asyncio.wait_for(self._writer.drain(), self._timeout)
            received = 0
            while True:
                raw = await asyncio.wait_for(self._readline(), self._timeout)
                received += len(raw)
                if received > proto.MAX_REPLY:
                    raise ControlSocketError("Control reply is too large")
                reply = self._parser.feed(proto.decode_line(raw))
                if reply is not None and not reply.is_event:
                    return reply
        except (OSError, TimeoutError) as error:
            await self.close()
            raise ControlSocketError(f"Control connection failed: {error}") from error
        except ControlSocketError:
            await self.close()
            raise
        except asyncio.CancelledError:
            # The reply to this command may still arrive: the connection can no
            # longer be trusted to answer the next one, so it is dropped.
            self._closed = True
            self._writer.close()
            raise

    async def _run(self, flow: Generator[str, proto.Reply, _T]) -> _T:
        async with self._lock:
            try:
                command = next(flow)
                while True:
                    command = flow.send(await self._exchange(command))
            except StopIteration as done:
                result: _T = done.value
                return result

    # -- operations ----------------------------------------------------------

    async def authenticate(self, password: str | None = None) -> None:
        """Authenticate with ``password``, or with Tor's cookie file when it is None."""
        await self._run(proto.authenticate(password))

    async def get_info(self, key: str) -> str:
        """Return the value of one ``GETINFO`` key."""
        return await self._run(proto.get_info(key))

    async def signal(self, name: str) -> None:
        """Send a signal such as ``"NEWNYM"``."""
        await self._run(proto.signal(name))

    async def set_conf(self, key: str, value: str | Iterable[str]) -> None:
        """Set one configuration option; a list repeats it."""
        await self._run(proto.set_conf(key, value))

    async def set_options(self, options: Mapping[str, str | Iterable[str]]) -> None:
        """Set several options in one SETCONF: all of them apply, or none."""
        await self._run(proto.set_options(options))

    async def reset_conf(self, *keys: str) -> None:
        """Restore the given options to their defaults."""
        await self._run(proto.reset_conf(*keys))

    async def get_conf(self, key: str) -> list[str]:
        """Values an option is set to; an empty list when it is at its default."""
        return await self._run(proto.get_conf(key))

    async def get_streams(self) -> list[proto.StreamStatus]:
        """List the streams Tor is carrying and the circuit each one uses."""
        return await self._run(proto.get_streams())

    async def get_circuits(self) -> list[proto.CircuitStatus]:
        """List the circuits Tor currently knows about."""
        return await self._run(proto.get_circuits())

    async def get_network_status(self, fingerprint: str) -> proto.RelayStatus:
        """Look up a relay's consensus entry by fingerprint."""
        return await self._run(proto.get_network_status(fingerprint))

    # -- lifecycle -----------------------------------------------------------

    def is_alive(self) -> bool:
        """False once the connection has been closed or has failed."""
        return not self._closed

    async def close(self) -> None:
        """Close the connection; safe to call more than once."""
        if self._closed:
            return
        self._closed = True
        self._writer.close()
        try:
            await self._writer.wait_closed()
        except OSError:
            pass

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.close()
