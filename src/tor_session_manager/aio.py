"""
Async Tor client for concurrent scraping.

``TorClientAsync`` covers the core of the sync :class:`TorClient` on asyncio:
requests go through an ``httpx.AsyncClient`` routed over Tor, and control
operations (readiness, rotation, exit selection) use the asyncio control-port
client, with no worker threads.

It is a subset, not a mirror. Circuit introspection, the circuit pool, header
rotation, pacing and ``wait_for_new_ip`` exist only on the sync client, and it
must be used as ``async with``: there is no per-call session outside it.
"""

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Container, Iterable
from contextlib import asynccontextmanager
from typing import Any, Self

import httpx

from .blocking import detect_block
from .client import TorClient
from .control import AsyncController, open_async_controller
from .exceptions import (
    BlockedResponseError,
    ControlAuthError,
    IPFetchError,
    TorConnectionError,
    TorNotReadyError,
    TorSessionError,
)
from .exits import format_exit_nodes
from .ip_checkers import fetch_ip_with_fallback_async
from .quality import CircuitHealth, measure_latency_async, measure_throughput_async
from .transport import (
    Verify,
    aclose,
    adapt_request_kwargs,
    httpx_errors,
    make_async_client,
    proxy_url,
    reject_proxy_overrides,
)

logger = logging.getLogger(__name__)

# Responses are plain ``httpx.Response`` objects, the same type the sync client
# returns. The old name stays importable.
AsyncResponse = httpx.Response


class TorClientAsync:
    """
    Async client for managing Tor sessions and concurrent requests.

    Example:
        >>> async with TorClientAsync() as client:
        ...     ip = await client.get_ip()
        ...     responses = await client.gather_requests(urls)
    """

    IP_CHECK_TIMEOUT = TorClient.IP_CHECK_TIMEOUT
    DEFAULT_LATENCY_URL = TorClient.DEFAULT_LATENCY_URL
    DEFAULT_THROUGHPUT_URL = TorClient.DEFAULT_THROUGHPUT_URL
    DEFAULT_MEASURE_TIMEOUT = TorClient.DEFAULT_MEASURE_TIMEOUT
    NEWNYM_INTERVAL = TorClient.NEWNYM_INTERVAL

    def __init__(
        self,
        control_port: int = TorClient.DEFAULT_CONTROL_PORT,
        socks_port: int = TorClient.DEFAULT_SOCKS_PORT,
        password: str | None = None,
        rotate_delay: float = TorClient.DEFAULT_ROTATE_DELAY,
        max_concurrency: int = 10,
        verify: Verify = True,
        impersonate: str | None = None,
    ) -> None:
        """
        Args:
            control_port: Tor control port (default: 9051).
            socks_port: Tor SOCKS proxy port (default: 9050).
            password: Control port password if not using cookie auth.
            rotate_delay: Seconds to wait after rotation (default: 2.0).
            max_concurrency: Requests :meth:`gather_requests` runs at once.
            verify: TLS verification: True (default), a CA bundle path, or
                an ``ssl.SSLContext``.
            impersonate: Browser to imitate at the TLS/HTTP2 level via
                curl_cffi; needs the ``[impersonate]`` extra.
        """
        self.control_port = control_port
        self.socks_port = socks_port
        self.password = password
        self.rotate_delay = rotate_delay
        self.max_concurrency = max_concurrency
        self.verify = verify
        self.impersonate = impersonate
        self._session: httpx.AsyncClient | None = None
        self._newnym_at: float | None = None
        # Requests in flight per session, and sessions replaced by a rotation
        # that are still serving some: those close when their last one ends.
        self._in_flight: dict[int, int] = {}
        self._retired: dict[int, httpx.AsyncClient] = {}

    # -- lifecycle ------------------------------------------------------------

    @property
    def proxy_url(self) -> str:
        """The ``socks5h://`` URL of Tor's SOCKS port."""
        return proxy_url(self.socks_port)

    def _new_session(self) -> httpx.AsyncClient:
        return make_async_client(
            self.proxy_url, verify=self.verify, impersonate=self.impersonate
        )

    async def __aenter__(self) -> Self:
        if not await self.is_ready():
            raise TorNotReadyError(
                "Tor is not ready. Ensure Tor is running and configured correctly."
            )
        self._session = self._new_session()
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        if self._session is not None:
            await aclose(self._session)
            self._session = None
        retired, self._retired = self._retired, {}
        for session in retired.values():
            await aclose(session)

    def _require_session(self) -> httpx.AsyncClient:
        if self._session is None:
            raise RuntimeError(
                "TorClientAsync must be used as an async context manager "
                "(`async with TorClientAsync() as client:`)"
            )
        return self._session

    @asynccontextmanager
    async def _borrow_session(self) -> AsyncIterator[httpx.AsyncClient]:
        """The current session, kept open until the borrower is done with it."""
        session = self._require_session()
        key = id(session)
        self._in_flight[key] = self._in_flight.get(key, 0) + 1
        try:
            yield session
        finally:
            self._in_flight[key] -= 1
            if not self._in_flight[key]:
                del self._in_flight[key]
                retired = self._retired.pop(key, None)
                if retired is not None:
                    await aclose(retired)

    async def _renew_session(self) -> None:
        """Replace the shared session, dropping its connections and cookies."""
        old = self._session
        if old is None:
            return
        self._session = self._new_session()
        if self._in_flight.get(id(old)):
            self._retired[id(old)] = old
        else:
            await aclose(old)

    # -- control plane --------------------------------------------------------

    async def _controller(self) -> AsyncController:
        try:
            return await open_async_controller(self.control_port, self.password)
        except TorSessionError:
            raise
        except Exception as e:
            raise TorConnectionError(f"Failed to connect to Tor controller: {e}") from e

    async def is_ready(self) -> bool:
        """
        True if Tor is reachable and fully bootstrapped.

        Raises:
            ControlAuthError: If Tor is running but rejects the credentials.
        """
        try:
            async with await self._controller() as controller:
                status = await controller.get_info("status/bootstrap-phase")
                return "PROGRESS=100" in status
        except ControlAuthError:
            raise
        except Exception as e:  # noqa: BLE001 - readiness is a yes/no answer
            logger.debug("Tor readiness check failed: %s", e)
            return False

    async def rotate(self) -> None:
        """
        Switch to a new Tor identity and wait ``rotate_delay`` seconds.

        Sends NEWNYM and starts a fresh HTTP session, so later requests open
        new connections on the new circuit and carry no cookies from before.
        Requests already in flight finish on the session they started on.

        Tor acts on at most one NEWNYM every ``NEWNYM_INTERVAL`` seconds, so a
        call made sooner after the previous one waits for the remainder first.
        """
        now = time.monotonic()
        send_at = now
        if self._newnym_at is not None:
            send_at = max(now, self._newnym_at + self.NEWNYM_INTERVAL)
        self._newnym_at = send_at
        if send_at > now:
            logger.debug("Waiting %.1fs for Tor's NEWNYM interval", send_at - now)
            await asyncio.sleep(send_at - now)
        async with await self._controller() as controller:
            await controller.signal("NEWNYM")
        await self._renew_session()
        await asyncio.sleep(self.rotate_delay)

    async def set_exit_nodes(
        self,
        countries: list[str] | None = None,
        fingerprints: list[str] | None = None,
        strict: bool = True,
    ) -> None:
        """
        Constrain which exit nodes Tor may use for new circuits.

        The constraint stays until :meth:`reset_exit_nodes`. Call
        :meth:`rotate` afterwards to build a circuit that honours it.

        Args:
            countries: ISO country codes.
            fingerprints: Relay fingerprints.
            strict: If True (default), Tor uses only matching exits; if False,
                it prefers them but may fall back.

        Raises:
            ValueError: If neither countries nor fingerprints are given.
            ControlReplyError: If Tor rejects the constraint.
        """
        exit_nodes = format_exit_nodes(countries=countries, fingerprints=fingerprints)
        async with await self._controller() as controller:
            await controller.set_options(
                {"ExitNodes": exit_nodes, "StrictNodes": "1" if strict else "0"}
            )

    async def set_exit_country(self, country: str, strict: bool = True) -> None:
        """Constrain exits to one country (see :meth:`set_exit_nodes`)."""
        await self.set_exit_nodes(countries=[country], strict=strict)

    async def reset_exit_nodes(self) -> None:
        """Clear any exit-node constraint set by :meth:`set_exit_nodes`."""
        async with await self._controller() as controller:
            await controller.reset_conf("ExitNodes", "StrictNodes")

    async def new_circuit(
        self,
        exit_country: str | None = None,
        exit_fingerprint: str | None = None,
        strict: bool = True,
        verify: bool = True,
    ) -> str | None:
        """
        Build a fresh circuit, optionally through a chosen exit.

        Args:
            exit_country: If given, constrain the exit to this country.
            exit_fingerprint: If given, constrain the exit to this relay.
            strict: See :meth:`set_exit_nodes`.
            verify: If True (default), confirm a working circuit exists by
                fetching the public IP.

        Returns:
            The new public IP if ``verify`` is True, else None.

        Raises:
            TorSessionError: If ``verify`` is True and no working circuit could
                be established with the requested constraints.
        """
        if exit_country or exit_fingerprint:
            await self.set_exit_nodes(
                countries=[exit_country] if exit_country else None,
                fingerprints=[exit_fingerprint] if exit_fingerprint else None,
                strict=strict,
            )
        await self.rotate()
        if not verify:
            return None
        try:
            return await self.get_ip()
        except IPFetchError as e:
            raise TorSessionError(
                "Could not establish a working circuit with the requested exit "
                f"constraints (the country may have no usable exit nodes): {e}"
            ) from e

    # -- data plane -----------------------------------------------------------

    async def get_ip(self) -> str:
        """Resolve the public exit IP, trying each checker in order."""
        async with self._borrow_session() as session:
            return await fetch_ip_with_fallback_async(session, self.IP_CHECK_TIMEOUT)

    async def request(
        self,
        url: str,
        method: str = "GET",
        timeout: float | None = None,
        **kwargs: Any,
    ) -> httpx.Response:
        """Make a request through Tor; proxy or transport overrides are rejected."""
        reject_proxy_overrides(kwargs, "TorClientAsync.request")
        kwargs = adapt_request_kwargs(kwargs, self.impersonate)
        async with self._borrow_session() as session:
            with httpx_errors(self.impersonate):
                return await session.request(
                    method, url, timeout=timeout or self.IP_CHECK_TIMEOUT, **kwargs
                )

    async def request_with_retry(
        self,
        url: str,
        method: str = "GET",
        max_rotations: int = 3,
        markers: Iterable[str] | None = None,
        statuses: Container[int] | None = None,
        timeout: float | None = None,
        **kwargs: Any,
    ) -> httpx.Response:
        """Like :meth:`request` but rotates the exit when blocked."""
        reason = None
        response = None
        for attempt in range(max_rotations + 1):
            response = await self.request(url, method=method, timeout=timeout, **kwargs)
            reason = detect_block(response, markers=markers, statuses=statuses)
            if reason is None:
                return response
            if attempt < max_rotations:
                logger.info("Response blocked (%s); rotating exit and retrying", reason)
                await self.rotate()
        raise BlockedResponseError(
            f"Still blocked after {max_rotations} rotation(s): {reason}",
            reason=reason,
            response=response,
        )

    async def measure_latency(
        self,
        url: str | None = None,
        samples: int = 3,
        timeout: float | None = None,
    ) -> float:
        """Measure request latency (median of N samples) in milliseconds."""
        async with self._borrow_session() as session:
            return await measure_latency_async(
                session,
                url or self.DEFAULT_LATENCY_URL,
                timeout or self.DEFAULT_MEASURE_TIMEOUT,
                samples=samples,
            )

    async def measure_throughput(
        self,
        url: str | None = None,
        timeout: float | None = None,
    ) -> float:
        """Measure download throughput in KB/s."""
        async with self._borrow_session() as session:
            return await measure_throughput_async(
                session,
                url or self.DEFAULT_THROUGHPUT_URL,
                timeout or self.DEFAULT_MEASURE_TIMEOUT,
            )

    async def benchmark(
        self,
        latency_url: str | None = None,
        throughput_url: str | None = None,
        samples: int = 3,
    ) -> CircuitHealth:
        """Benchmark the current circuit (best-effort latency + throughput)."""
        latency_ms: float | None = None
        throughput_kbps: float | None = None
        try:
            latency_ms = await self.measure_latency(url=latency_url, samples=samples)
        except Exception as e:  # noqa: BLE001 - best-effort
            logger.debug("Latency measurement failed: %s", e)
        try:
            throughput_kbps = await self.measure_throughput(url=throughput_url)
        except Exception as e:  # noqa: BLE001 - best-effort
            logger.debug("Throughput measurement failed: %s", e)
        return CircuitHealth(
            latency_ms=latency_ms,
            throughput_kbps=throughput_kbps,
            samples=samples,
            measured_at=time.time(),
        )

    async def gather_requests(
        self,
        urls: Iterable[str],
        method: str = "GET",
        **kwargs: Any,
    ) -> list[httpx.Response | None]:
        """
        Fetch many URLs concurrently through Tor.

        Concurrency is bounded by ``max_concurrency`` via a semaphore. A URL
        that errors resolves to ``None`` in its position (results stay aligned
        with ``urls``).
        """
        semaphore = asyncio.Semaphore(self.max_concurrency)

        async def _fetch(url: str) -> httpx.Response | None:
            async with semaphore:
                try:
                    return await self.request(url, method=method, **kwargs)
                except Exception as e:  # noqa: BLE001 - tolerant per-URL
                    logger.debug("Request to %s failed: %s", url, e)
                    return None

        return await asyncio.gather(*(_fetch(url) for url in urls))
