"""
Async Tor client for concurrent scraping.

``TorClientAsync`` is the asyncio counterpart of the sync :class:`TorClient`:
requests go through an ``httpx.AsyncClient`` routed over Tor, and control
operations (readiness, rotation, exit selection, circuit introspection) use
the asyncio control-port client, with no worker threads.

Two things exist only on the sync client: the circuit pool and the stem control
backend. And it must be used as ``async with`` (or closed with
:meth:`TorClientAsync.aclose`): there is no per-call session outside it.
"""

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Container, Iterable
from contextlib import asynccontextmanager
from typing import Any, Literal, Self, overload

import httpx

from ._base import ClientBase
from .blocking import detect_block
from .circuits import CircuitInfo, parse_circuit_async
from .control import AsyncController, open_async_controller
from .exceptions import (
    ControlAuthError,
    ControllerError,
    IPFetchError,
    TorConnectionError,
    TorNotReadyError,
    TorSessionError,
)
from .ip_checkers import fetch_ip_with_fallback_async
from .quality import CircuitHealth, measure_latency_async, measure_throughput_async
from .transport import (
    Verify,
    aclose,
    httpx_errors,
    make_async_client,
)

logger = logging.getLogger(__name__)

# Responses are plain ``httpx.Response`` objects, the same type the sync client
# returns. The old name stays importable.
AsyncResponse = httpx.Response


class TorClientAsync(ClientBase):
    """
    Async client for managing Tor sessions and concurrent requests.

    Example:
        >>> async with TorClientAsync() as client:
        ...     ip = await client.get_ip()
        ...     responses = await client.gather_requests(urls)
    """

    def __init__(
        self,
        control_port: int = ClientBase.DEFAULT_CONTROL_PORT,
        socks_port: int = ClientBase.DEFAULT_SOCKS_PORT,
        password: str | None = None,
        rotate_delay: float = ClientBase.DEFAULT_ROTATE_DELAY,
        max_concurrency: int = 10,
        rotate_headers: bool = False,
        rate_limit: float | None = None,
        verify: Verify = True,
        impersonate: str | None = None,
        control_host: str = "127.0.0.1",
        socks_host: str = "127.0.0.1",
        control_socket: str | None = None,
    ) -> None:
        """
        Args:
            control_port: Tor control port (default: 9051).
            socks_port: Tor SOCKS proxy port (default: 9050).
            password: Control port password if not using cookie auth.
            rotate_delay: Seconds to wait after rotation (default: 2.0).
            max_concurrency: Requests :meth:`gather_requests` runs at once.
            rotate_headers: Rotate browser header profiles per request
                (default: False).
            rate_limit: If set, minimum seconds between requests per host, with
                adaptive backoff on 429/503 (default: None, no pacing).
            verify: TLS verification: True (default), a CA bundle path, or
                an ``ssl.SSLContext``.
            impersonate: Browser to imitate at the TLS/HTTP2 level via
                curl_cffi; needs the ``[impersonate]`` extra.
            control_host: Host of the control port (default: localhost). The
                control connection is not encrypted: on another machine, the
                password and every command cross the network in the clear.
            socks_host: Host of the SOCKS port (default: localhost). Traffic
                to a remote SOCKS port is not protected until it reaches Tor.
            control_socket: Path of Tor's control Unix socket
                (``ControlSocket``); used instead of the control host and port.
        """
        super().__init__(
            control_port=control_port,
            socks_port=socks_port,
            password=password,
            rotate_delay=rotate_delay,
            rotate_headers=rotate_headers,
            rate_limit=rate_limit,
            verify=verify,
            impersonate=impersonate,
            control_host=control_host,
            socks_host=socks_host,
            control_socket=control_socket,
        )
        self.max_concurrency = max_concurrency
        self._session: httpx.AsyncClient | None = None
        # Requests in flight per session, and sessions replaced by a rotation
        # that are still serving some: those close when their last one ends.
        self._in_flight: dict[int, int] = {}
        self._retired: dict[int, httpx.AsyncClient] = {}

    # -- lifecycle ------------------------------------------------------------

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
        await self.aclose()

    async def aclose(self) -> None:
        """
        Close the HTTP sessions; safe to call more than once.

        Leaving the ``async with`` block calls it. Use it directly when the
        client's lifetime does not fit a block.
        """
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
            return await open_async_controller(
                self.control_port,
                self.password,
                address=self.control_host,
                socket_path=self.control_socket,
            )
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
        wait = self._newnym_wait()
        if wait > 0:
            logger.debug("Waiting %.1fs for Tor's NEWNYM interval", wait)
            await asyncio.sleep(wait)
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
        options = self._exit_options(countries, fingerprints, strict)
        async with await self._controller() as controller:
            await controller.set_options(options)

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
            raise self._no_working_circuit(e) from e

    @asynccontextmanager
    async def pinned_exit(
        self,
        countries: list[str] | None = None,
        fingerprints: list[str] | None = None,
        strict: bool = True,
    ) -> AsyncIterator[Self]:
        """
        Pin the exit for the duration of an ``async with`` block, then clear it.

        Applies the constraint, rotates to a matching circuit, yields, and on
        exit always puts back the exit constraint Tor had before the block.
        """
        previous: dict[str, list[str]] | None = None
        try:
            async with await self._controller() as controller:
                previous = {
                    key: await controller.get_conf(key)
                    for key in ("ExitNodes", "StrictNodes")
                }
        except ControllerError as e:
            logger.debug("Could not read the current exit constraint: %s", e)
        await self.set_exit_nodes(
            countries=countries, fingerprints=fingerprints, strict=strict
        )
        try:
            await self.rotate()
            yield self
        finally:
            if previous is None:
                await self.reset_exit_nodes()
            else:
                async with await self._controller() as controller:
                    await controller.set_options(previous)

    async def wait_for_new_ip(
        self,
        previous_ip: str | None = None,
        max_attempts: int = 5,
    ) -> str:
        """
        Rotate the circuit until the exit IP actually changes.

        Args:
            previous_ip: The IP to change away from. If None, it is captured
                with ``get_ip()`` before rotating.
            max_attempts: Maximum number of rotations to try (default: 5).

        Returns:
            The new (different) public IP address.

        Raises:
            TorSessionError: If the IP does not change after ``max_attempts``.
        """
        if previous_ip is None:
            previous_ip = await self.get_ip()
        for _ in range(max_attempts):
            await self.rotate()
            current_ip = await self.get_ip()
            if current_ip != previous_ip:
                return current_ip
        raise self._ip_unchanged(max_attempts, previous_ip)

    async def list_circuits(self) -> list[CircuitInfo]:
        """List all Tor circuits currently known to the controller."""
        return (await self._circuits())[0]

    async def _circuits(self) -> tuple[list[CircuitInfo], str | None]:
        """Every circuit, and the id of the one carrying traffic if known."""
        async with await self._controller() as controller:
            circuits = [
                await parse_circuit_async(controller, circuit)
                for circuit in await controller.get_circuits()
            ]
            try:
                in_use = self._stream_circuit_id(await controller.get_streams())
            except ControllerError as e:
                logger.debug("Could not list streams: %s", e)
                in_use = None
            return circuits, in_use

    async def get_circuit_info(self, circuit_id: str | None = None) -> CircuitInfo:
        """
        Get details for a specific circuit, or the active one.

        With ``circuit_id`` None, the circuit carrying the newest open stream
        is returned when Tor reports one; otherwise the most recently created
        circuit that is BUILT and of GENERAL purpose.

        Raises:
            TorSessionError: If the circuit id is not found, or no active
                circuit exists.
        """
        circuits, in_use = await self._circuits()
        return self._select_circuit(circuits, circuit_id, in_use)

    async def get_exit_country(self, circuit_id: str | None = None) -> str | None:
        """ISO country code of a circuit's exit relay, or None if unresolved."""
        return (await self.get_circuit_info(circuit_id)).exit_country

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
        kwargs, host, wait = self._prepare_request(
            url, kwargs, "TorClientAsync.request"
        )
        if wait > 0:
            logger.debug("Pacing %s: sleeping %.2fs", host, wait)
            await asyncio.sleep(wait)
        async with self._borrow_session() as session:
            with httpx_errors(self.impersonate):
                response = await session.request(
                    method, url, timeout=timeout or self.IP_CHECK_TIMEOUT, **kwargs
                )
        self._record_response(host, response)
        return response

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
        raise self._still_blocked(max_rotations, reason, response)

    async def is_exit_blocklisted(self, url: str) -> str | None:
        """The block reason when fetching ``url`` looks blocked, else None."""
        return detect_block(await self.request(url))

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

    @overload
    async def gather_requests(
        self,
        urls: Iterable[str],
        method: str = "GET",
        *,
        return_exceptions: Literal[False] = False,
        **kwargs: Any,
    ) -> list[httpx.Response | None]: ...

    @overload
    async def gather_requests(
        self,
        urls: Iterable[str],
        method: str = "GET",
        *,
        return_exceptions: Literal[True],
        **kwargs: Any,
    ) -> list[httpx.Response | Exception]: ...

    async def gather_requests(
        self,
        urls: Iterable[str],
        method: str = "GET",
        *,
        return_exceptions: bool = False,
        **kwargs: Any,
    ) -> list[httpx.Response | None] | list[httpx.Response | Exception]:
        """
        Fetch many URLs concurrently through Tor.

        Concurrency is bounded by ``max_concurrency`` via a semaphore, and
        results stay aligned with ``urls``.

        Args:
            urls: The URLs to fetch.
            method: HTTP method for all of them (default: "GET").
            return_exceptions: What a failed URL leaves in its position: None
                (default), or with True the exception itself, so the cause is
                not lost.
            **kwargs: Passed through to :meth:`request`.
        """
        semaphore = asyncio.Semaphore(self.max_concurrency)

        async def _fetch(url: str) -> httpx.Response | Exception | None:
            async with semaphore:
                try:
                    return await self.request(url, method=method, **kwargs)
                except Exception as e:  # noqa: BLE001 - tolerant per-URL
                    logger.debug("Request to %s failed: %s", url, e)
                    return e if return_exceptions else None

        results: list[Any] = await asyncio.gather(*(_fetch(url) for url in urls))
        return results
