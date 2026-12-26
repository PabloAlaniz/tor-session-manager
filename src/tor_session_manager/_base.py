"""
What the blocking and the asyncio client share.

Settings, constants and every decision that involves no I/O live here, so
both clients behave the same and differ only in how they wait and talk.
"""

import time
from typing import Any
from urllib.parse import urlparse

from .circuits import CircuitInfo
from .exceptions import BlockedResponseError, TorSessionError
from .exits import format_exit_nodes
from .fingerprint import HeaderRotator
from .pacing import RateLimiter
from .transport import (
    Verify,
    adapt_request_kwargs,
    proxies_dict,
    proxy_url,
    reject_proxy_overrides,
)


class ClientBase:
    """Settings and I/O-free logic common to ``TorClient`` and ``TorClientAsync``."""

    DEFAULT_CONTROL_PORT = 9051
    DEFAULT_SOCKS_PORT = 9050
    DEFAULT_ROTATE_DELAY = 2.0
    # Tor acts on at most one NEWNYM every 10 seconds; a faster one is deferred.
    NEWNYM_INTERVAL = 10.0
    IP_CHECK_TIMEOUT = 30
    CIRCUIT_STATUS_BUILT = "BUILT"
    CIRCUIT_PURPOSE_GENERAL = "GENERAL"
    # Endpoints that answer Tor exits reliably: a small reply from the Tor
    # Project for latency, and a body of exactly 100 KiB for throughput.
    DEFAULT_LATENCY_URL = "https://check.torproject.org/api/ip"
    DEFAULT_THROUGHPUT_URL = "https://speed.cloudflare.com/__down?bytes=102400"
    DEFAULT_MEASURE_TIMEOUT = 30

    def __init__(
        self,
        control_port: int,
        socks_port: int,
        password: str | None,
        rotate_delay: float,
        rotate_headers: bool,
        rate_limit: float | None,
        verify: Verify,
        impersonate: str | None,
        control_host: str,
        socks_host: str,
        control_socket: str | None,
    ) -> None:
        if impersonate and rotate_headers:
            raise ValueError(
                "rotate_headers and impersonate conflict: impersonate already "
                "sends the headers of the browser it imitates"
            )
        self.control_port = control_port
        self.socks_port = socks_port
        self.control_host = control_host
        self.socks_host = socks_host
        self.control_socket = control_socket
        self.password = password
        self.rotate_delay = rotate_delay
        self.verify = verify
        self.impersonate = impersonate
        self._newnym_at: float | None = None
        self._header_rotator = HeaderRotator() if rotate_headers else None
        self._rate_limiter = (
            RateLimiter(min_interval=rate_limit) if rate_limit is not None else None
        )

    @property
    def proxy_url(self) -> str:
        """
        The ``socks5h://`` URL of Tor's SOCKS port (DNS resolved by Tor).

        Example:
            >>> httpx.get(url, proxy=client.proxy_url)
        """
        return proxy_url(self.socks_port, host=self.socks_host)

    @property
    def proxies(self) -> dict[str, str]:
        """
        Proxy mapping in the shape ``requests`` expects.

        Example:
            >>> requests.get(url, proxies=client.proxies)  # needs requests[socks]
        """
        return proxies_dict(self.proxy_url)

    def _newnym_wait(self) -> float:
        """Seconds to wait before Tor will act on another NEWNYM; books the slot."""
        now = time.monotonic()
        send_at = now
        if self._newnym_at is not None:
            send_at = max(now, self._newnym_at + self.NEWNYM_INTERVAL)
        self._newnym_at = send_at
        return send_at - now

    def _prepare_request(
        self, url: str, kwargs: dict[str, Any], owner: str
    ) -> tuple[dict[str, Any], str, float]:
        """Validated request options, the host to pace, and how long to wait."""
        reject_proxy_overrides(kwargs, owner)
        if self._header_rotator is not None and "headers" not in kwargs:
            kwargs["headers"] = self._header_rotator.next()
        kwargs = adapt_request_kwargs(kwargs, self.impersonate)
        host, wait = "", 0.0
        if self._rate_limiter is not None:
            host = urlparse(url).hostname or ""
            wait = self._rate_limiter.reserve(host)
        return kwargs, host, wait

    def _record_response(self, host: str, response: Any) -> None:
        if self._rate_limiter is not None:
            self._rate_limiter.record(host, response.status_code)

    @staticmethod
    def _exit_options(
        countries: list[str] | None, fingerprints: list[str] | None, strict: bool
    ) -> dict[str, str]:
        # Set together in one command: ExitNodes never applies without its
        # StrictNodes.
        return {
            "ExitNodes": format_exit_nodes(
                countries=countries, fingerprints=fingerprints
            ),
            "StrictNodes": "1" if strict else "0",
        }

    @staticmethod
    def _stream_circuit_id(streams: Any) -> str | None:
        """Id of the circuit carrying the newest open stream, if there is one."""
        newest: tuple[int, str] | None = None
        try:
            for stream in streams:
                circ_id, stream_id = str(stream.circ_id), str(stream.id)
                if stream.status != "SUCCEEDED" or circ_id in ("", "0"):
                    continue
                order = int(stream_id) if stream_id.isdigit() else 0
                if newest is None or order >= newest[0]:
                    newest = (order, circ_id)
        except (AttributeError, TypeError):
            return None
        return newest[1] if newest else None

    def _select_circuit(
        self,
        circuits: list[CircuitInfo],
        circuit_id: str | None,
        in_use: str | None = None,
    ) -> CircuitInfo:
        """The circuit with ``circuit_id``, or the active one when it is None.

        ``in_use`` is the circuit known to be carrying traffic right now; when
        it is not known, the newest general-purpose circuit is the best guess.
        """
        if circuit_id is not None:
            for circuit in circuits:
                if circuit.id == circuit_id:
                    return circuit
            raise TorSessionError(f"Circuit '{circuit_id}' not found")

        for circuit in circuits:
            if in_use is not None and circuit.id == in_use:
                return circuit

        candidates = [
            c
            for c in circuits
            if c.status == self.CIRCUIT_STATUS_BUILT
            and c.purpose == self.CIRCUIT_PURPOSE_GENERAL
        ]
        if not candidates:
            raise TorSessionError("No active (BUILT/GENERAL) circuit found")

        # Most recently created wins; fall back to id order if 'created' is None.
        candidates.sort(key=lambda c: (c.created or "", c.id))
        return candidates[-1]

    @staticmethod
    def _still_blocked(
        max_rotations: int, reason: str | None, response: Any
    ) -> BlockedResponseError:
        return BlockedResponseError(
            f"Still blocked after {max_rotations} rotation(s): {reason}",
            reason=reason,
            response=response,
        )

    @staticmethod
    def _no_working_circuit(error: Exception) -> TorSessionError:
        return TorSessionError(
            "Could not establish a working circuit with the requested exit "
            f"constraints (the country may have no usable exit nodes): {error}"
        )

    @staticmethod
    def _ip_unchanged(max_attempts: int, previous_ip: str) -> TorSessionError:
        return TorSessionError(
            f"IP did not change after {max_attempts} rotation attempts "
            f"(still {previous_ip})"
        )
