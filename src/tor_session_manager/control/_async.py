"""asyncio control-port connection (same flows as the blocking one)."""

import asyncio
from collections.abc import Generator, Iterable
from typing import TypeVar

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
    ) -> "AsyncController":
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(address, port, limit=proto.MAX_LINE),
                timeout,
            )
        except (OSError, asyncio.TimeoutError) as error:
            raise ControlSocketError(
                f"Cannot connect to Tor's control port {address}:{port}: {error}"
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
            while True:
                raw = await asyncio.wait_for(self._readline(), self._timeout)
                reply = self._parser.feed(proto.decode_line(raw))
                if reply is not None and not reply.is_event:
                    return reply
        except (OSError, asyncio.TimeoutError) as error:
            await self.close()
            raise ControlSocketError(f"Control connection failed: {error}") from error
        except ControlSocketError:
            await self.close()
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
        await self._run(proto.authenticate(password))

    async def get_info(self, key: str) -> str:
        return await self._run(proto.get_info(key))

    async def signal(self, name: str) -> None:
        await self._run(proto.signal(name))

    async def set_conf(self, key: str, value: str | Iterable[str]) -> None:
        await self._run(proto.set_conf(key, value))

    async def reset_conf(self, *keys: str) -> None:
        await self._run(proto.reset_conf(*keys))

    async def get_circuits(self) -> list[proto.CircuitStatus]:
        return await self._run(proto.get_circuits())

    async def get_network_status(self, fingerprint: str) -> proto.RelayStatus:
        return await self._run(proto.get_network_status(fingerprint))

    # -- lifecycle -----------------------------------------------------------

    def is_alive(self) -> bool:
        return not self._closed

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._writer.close()
        try:
            await self._writer.wait_closed()
        except OSError:
            pass

    async def __aenter__(self) -> "AsyncController":
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.close()
