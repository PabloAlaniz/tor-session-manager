"""Blocking control-port connection."""

import socket
import threading
from collections.abc import Generator, Iterable, Mapping
from typing import Self, TypeVar

from ..exceptions import ControlSocketError
from . import _protocol as proto

_T = TypeVar("_T")

DEFAULT_TIMEOUT = 30.0


class Controller:
    """
    A connection to Tor's control port.

    Example:
        >>> with Controller.from_port(port=9051) as controller:
        ...     controller.authenticate()
        ...     controller.signal("NEWNYM")
    """

    def __init__(self, sock: socket.socket) -> None:
        self._socket = sock
        self._file = sock.makefile("rb")
        self._parser = proto.ReplyParser()
        self._lock = threading.Lock()
        self._closed = False

    @classmethod
    def from_port(
        cls,
        address: str = "127.0.0.1",
        port: int = 9051,
        timeout: float | None = DEFAULT_TIMEOUT,
    ) -> Self:
        """Connect to a control port; ``timeout`` bounds connect and every reply."""
        try:
            sock = socket.create_connection((address, port), timeout=timeout)
        except OSError as error:
            raise ControlSocketError(
                f"Cannot connect to Tor's control port {address}:{port}: {error}"
            ) from error
        return cls(sock)

    @classmethod
    def from_socket(cls, path: str, timeout: float | None = DEFAULT_TIMEOUT) -> Self:
        """Connect to a control Unix socket (Tor's ``ControlSocket`` option)."""
        if not hasattr(socket, "AF_UNIX"):
            raise ControlSocketError("Unix sockets are not available on this system")
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            sock.settimeout(timeout)
            sock.connect(path)
        except OSError as error:
            sock.close()
            raise ControlSocketError(
                f"Cannot connect to Tor's control socket {path}: {error}"
            ) from error
        return cls(sock)

    # -- transport -----------------------------------------------------------

    def _exchange(self, command: str) -> proto.Reply:
        if self._closed:
            raise ControlSocketError("Control connection is closed")
        try:
            self._socket.sendall(command.encode() + b"\r\n")
            received = 0
            while True:
                raw = self._file.readline(proto.MAX_LINE)
                received += len(raw)
                if received > proto.MAX_REPLY:
                    raise ControlSocketError("Control reply is too large")
                line = proto.decode_line(raw)
                reply = self._parser.feed(line)
                if reply is not None and not reply.is_event:
                    return reply
        except OSError as error:
            self.close()
            raise ControlSocketError(f"Control connection failed: {error}") from error
        except ControlSocketError:
            self.close()
            raise

    def _run(self, flow: Generator[str, proto.Reply, _T]) -> _T:
        with self._lock:
            try:
                command = next(flow)
                while True:
                    command = flow.send(self._exchange(command))
            except StopIteration as done:
                result: _T = done.value
                return result

    # -- operations ----------------------------------------------------------

    def authenticate(self, password: str | None = None) -> None:
        """Authenticate with ``password``, or with Tor's cookie file when it is None."""
        self._run(proto.authenticate(password))

    def get_info(self, key: str) -> str:
        """Return the value of one ``GETINFO`` key."""
        return self._run(proto.get_info(key))

    def signal(self, name: str) -> None:
        """Send a signal such as ``"NEWNYM"``."""
        self._run(proto.signal(name))

    def set_conf(self, key: str, value: str | Iterable[str]) -> None:
        """Set one configuration option; a list repeats it."""
        self._run(proto.set_conf(key, value))

    def set_options(self, options: Mapping[str, str | Iterable[str]]) -> None:
        """Set several options in one SETCONF: all of them apply, or none."""
        self._run(proto.set_options(options))

    def reset_conf(self, *keys: str) -> None:
        """Restore the given options to their defaults."""
        self._run(proto.reset_conf(*keys))

    def get_conf(self, key: str) -> list[str]:
        """Values an option is set to; an empty list when it is at its default."""
        return self._run(proto.get_conf(key))

    def get_streams(self) -> list[proto.StreamStatus]:
        """List the streams Tor is carrying and the circuit each one uses."""
        return self._run(proto.get_streams())

    def get_circuits(self) -> list[proto.CircuitStatus]:
        """List the circuits Tor currently knows about."""
        return self._run(proto.get_circuits())

    def get_network_status(self, fingerprint: str) -> proto.RelayStatus:
        """Look up a relay's consensus entry by fingerprint."""
        return self._run(proto.get_network_status(fingerprint))

    # -- lifecycle -----------------------------------------------------------

    def is_alive(self) -> bool:
        """False once the connection has been closed or has failed."""
        return not self._closed

    def close(self) -> None:
        """Close the connection; safe to call more than once."""
        if self._closed:
            return
        self._closed = True
        for resource in (self._file, self._socket):
            try:
                resource.close()
            except OSError:
                pass

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
