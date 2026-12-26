"""
Tor Session Manager - Client module

A Python client for managing Tor circuits and sessions programmatically.
"""

import logging
import time
from collections.abc import Container, Iterable, Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any, Self

import httpx

from ._base import ClientBase
from .blocking import detect_block
from .circuits import CircuitInfo, parse_circuit
from .control import check_backend, open_controller
from .exceptions import (
    ControlAuthError,
    ControllerError,
    IPFetchError,
    TorConnectionError,
    TorNotReadyError,
    TorSessionError,
)
from .ip_checkers import fetch_ip_with_fallback
from .quality import CircuitHealth, measure_latency, measure_throughput
from .transport import (
    Verify,
    httpx_errors,
    make_client,
)

if TYPE_CHECKING:
    from .pool import CircuitPool

logger = logging.getLogger(__name__)


class TorClient(ClientBase):
    """
    A client for managing Tor sessions and rotating circuits.

    Use cases:
        - Ethical web scraping with IP rotation
        - Security research and penetration testing
        - Privacy testing for applications
        - Academic network research

    Example:
        >>> with TorClient() as client:
        ...     print(f"Current IP: {client.get_ip()}")
        ...     client.rotate()
        ...     print(f"New IP: {client.get_ip()}")
    """

    def __init__(
        self,
        control_port: int = ClientBase.DEFAULT_CONTROL_PORT,
        socks_port: int = ClientBase.DEFAULT_SOCKS_PORT,
        password: str | None = None,
        rotate_delay: float = ClientBase.DEFAULT_ROTATE_DELAY,
        rotate_headers: bool = False,
        rate_limit: float | None = None,
        control_backend: str = "native",
        verify: Verify = True,
        impersonate: str | None = None,
        control_host: str = "127.0.0.1",
        socks_host: str = "127.0.0.1",
        control_socket: str | None = None,
    ) -> None:
        """
        Initialize the Tor client.

        Args:
            control_port: Tor control port (default: 9051)
            socks_port: Tor SOCKS proxy port (default: 9050)
            password: Control port password if not using cookie auth
            rotate_delay: Seconds to wait after rotation (default: 2.0)
            rotate_headers: Rotate browser header profiles per request via
                :meth:`request` (default: False)
            rate_limit: If set, minimum seconds between requests per host, with
                adaptive backoff on 429/503 (default: None, no pacing)
            control_backend: ``"native"`` (default) uses the built-in control
                port client; ``"stem"`` uses stem, which must be installed
            verify: TLS verification for every request: True (default), a CA
                bundle path, or an ``ssl.SSLContext``
            impersonate: Browser to imitate at the TLS/HTTP2 level (e.g.
                ``"chrome"``, ``"firefox"``, ``"safari"``) via curl_cffi; needs
                the ``[impersonate]`` extra. Responses are then
                ``curl_cffi`` responses with the same core attributes.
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
        self.control_backend = check_backend(control_backend)
        self._session: httpx.Client | None = None

    def __enter__(self) -> Self:
        """Context manager entry - verifies Tor is ready."""
        if not self.is_ready():
            raise TorNotReadyError(
                "Tor is not ready. Ensure Tor is running and configured correctly."
            )
        self._session = self._create_session()
        return self

    def __exit__(self, *exc_info: object) -> None:
        """Context manager exit - cleanup."""
        self.close()

    def close(self) -> None:
        """
        Close the HTTP session opened by ``with``; safe to call more than once.

        Leaving the ``with`` block calls it. Use it directly when the client's
        lifetime does not fit a block (it was entered with ``__enter__``, or it
        is managed by an ``ExitStack``).
        """
        if self._session:
            self._session.close()
            self._session = None

    def _create_session(self) -> httpx.Client:
        """Create an HTTP client routed through Tor (see :mod:`.transport`)."""
        return make_client(
            self.proxy_url, verify=self.verify, impersonate=self.impersonate
        )

    def _get_controller(self) -> Any:
        """Get an authenticated Tor controller connection."""
        try:
            return open_controller(
                self.control_port,
                self.password,
                backend=self.control_backend,
                address=self.control_host,
                socket_path=self.control_socket,
            )
        except TorSessionError:
            raise
        except Exception as e:
            raise TorConnectionError(f"Failed to connect to Tor controller: {e}") from e

    @contextmanager
    def _control(self) -> Iterator[Any]:
        """An authenticated controller whose failures are library exceptions."""
        with self._get_controller() as controller:
            try:
                yield controller
            except (TorSessionError, ValueError):
                raise
            except Exception as e:
                raise ControllerError(f"Tor control command failed: {e}") from e

    def is_ready(self) -> bool:
        """
        Check if Tor is running and fully bootstrapped.

        Returns:
            True if Tor is ready, False otherwise (not running, not reachable
            or still bootstrapping).

        Raises:
            ControlAuthError: If Tor is running but rejects the credentials
                (wrong password, unreadable cookie file). Waiting does not fix
                that, so it is not reported as "not ready".
        """
        try:
            with self._get_controller() as controller:
                status = controller.get_info("status/bootstrap-phase")
                is_ready: bool = "PROGRESS=100" in status
                logger.debug(f"Tor bootstrap status: {status}")
                return is_ready
        except ControlAuthError:
            raise
        except TorConnectionError:
            return False
        except Exception as e:
            logger.warning(f"Error checking Tor status: {e}")
            return False

    def _await_newnym_slot(self) -> None:
        """Sleep until Tor will act on another NEWNYM from this client."""
        wait = self._newnym_wait()
        if wait > 0:
            logger.debug("Waiting %.1fs for Tor's NEWNYM interval", wait)
            time.sleep(wait)

    def _renew_session(self) -> None:
        """Replace the shared HTTP session, dropping its connections and cookies."""
        if self._session is None:
            return
        self._session.close()
        self._session = self._create_session()

    def rotate(self) -> None:
        """
        Switch to a new Tor identity (new circuit, usually a new exit IP).

        Sends the NEWNYM signal, so Tor uses fresh circuits for new
        connections, and starts a fresh HTTP session: connections kept alive
        from before the rotation would stay on the old circuit, and cookies
        would link the new identity to the old one, so both are dropped.

        Tor acts on at most one NEWNYM every ``NEWNYM_INTERVAL`` seconds. A
        call made sooner after the previous one waits for the remainder first,
        so every rotation takes effect.

        Raises:
            TorConnectionError: If unable to connect to Tor controller.
            ControllerError: If Tor refuses the signal.
        """
        logger.info("Requesting new Tor identity...")
        self._await_newnym_slot()
        with self._control() as controller:
            controller.signal("NEWNYM")
            logger.debug("NEWNYM signal sent successfully")

        self._renew_session()

        # Wait for the new circuit to be established
        time.sleep(self.rotate_delay)
        logger.info("Circuit rotation complete")

    def get_ip(self) -> str:
        """
        Get the current public IP address as seen through Tor.

        Tries several IP-check endpoints in order (see
        :data:`tor_session_manager.ip_checkers.IP_CHECKERS`) so a single
        service outage does not break IP resolution.

        Returns:
            The public IP address string.

        Raises:
            AllIPCheckersFailedError: If every IP checker fails.
            IPFetchError: For other IP resolution failures.
        """
        session = self._session or self._create_session()

        try:
            return fetch_ip_with_fallback(session, self.IP_CHECK_TIMEOUT)
        finally:
            if not self._session:
                session.close()

    def wait_for_new_ip(
        self,
        previous_ip: str | None = None,
        max_attempts: int = 5,
    ) -> str:
        """
        Rotate the circuit until the exit IP actually changes.

        A single ``rotate()`` can occasionally reuse the same exit node, so
        the observed IP may not change. This method rotates repeatedly until
        it observes a different IP or runs out of attempts.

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
            previous_ip = self.get_ip()

        for attempt in range(1, max_attempts + 1):
            self.rotate()
            current_ip = self.get_ip()
            if current_ip != previous_ip:
                logger.info(
                    "New IP obtained after %d rotation(s): %s",
                    attempt,
                    current_ip,
                )
                return current_ip
            logger.debug(
                "IP unchanged after rotation %d/%d (%s)",
                attempt,
                max_attempts,
                current_ip,
            )

        raise self._ip_unchanged(max_attempts, previous_ip)

    @contextmanager
    def rotated_session(self) -> Iterator[Self]:
        """
        Context manager that rotates the circuit before yielding.

        Example:
            >>> client = TorClient()
            >>> with client.rotated_session():
            ...     # Make requests with a fresh circuit
            ...     response = httpx.get(url, proxy=client.proxy_url)

        Yields:
            The TorClient instance with a fresh circuit.
        """
        self.rotate()
        try:
            yield self
        finally:
            pass  # Circuit will be reused until next rotation

    def list_circuits(self) -> list[CircuitInfo]:
        """
        List all Tor circuits currently known to the controller.

        Returns:
            A list of :class:`CircuitInfo` snapshots.

        Raises:
            TorConnectionError: If unable to connect to the Tor controller.
        """
        return self._circuits()[0]

    def _circuits(self) -> tuple[list[CircuitInfo], str | None]:
        """Every circuit, and the id of the one carrying traffic if known."""
        with self._control() as controller:
            circuits = [
                parse_circuit(controller, circuit)
                for circuit in controller.get_circuits()
            ]
            try:
                in_use = self._stream_circuit_id(controller.get_streams())
            except Exception as e:  # noqa: BLE001 - only refines the choice
                logger.debug("Could not list streams: %s", e)
                in_use = None
            return circuits, in_use

    def _exit_settings(self) -> dict[str, list[str]] | None:
        """Tor's current exit constraint, or None if it cannot be read."""
        try:
            with self._control() as controller:
                if self.control_backend == "stem":
                    return {
                        key: list(controller.get_conf(key, [], True))
                        for key in ("ExitNodes", "StrictNodes")
                    }
                return {
                    key: controller.get_conf(key)
                    for key in ("ExitNodes", "StrictNodes")
                }
        except ControllerError as e:
            logger.debug("Could not read the current exit constraint: %s", e)
            return None

    def get_circuit_info(self, circuit_id: str | None = None) -> CircuitInfo:
        """
        Get details for a specific circuit, or the active one.

        When ``circuit_id`` is None, the "active" circuit is chosen: the one
        carrying the newest open stream, when Tor reports one (a request made
        moments ago keeps its connection, and so its stream, open). Otherwise
        it is a best guess: the most recently created circuit that is BUILT
        and of GENERAL purpose. Streams of other programs using the same Tor
        count too.

        Args:
            circuit_id: The circuit id to inspect, or None for the active one.

        Returns:
            A :class:`CircuitInfo` snapshot.

        Raises:
            TorSessionError: If the circuit id is not found, or no active
                circuit exists.
            TorConnectionError: If unable to connect to the Tor controller.
        """
        circuits, in_use = self._circuits()
        return self._select_circuit(circuits, circuit_id, in_use)

    def get_exit_country(self, circuit_id: str | None = None) -> str | None:
        """
        Get the ISO country code of a circuit's exit relay.

        Args:
            circuit_id: The circuit to inspect, or None for the active one.

        Returns:
            The exit relay's country code, or None if it cannot be resolved.

        Raises:
            TorSessionError: If no matching/active circuit exists.
            TorConnectionError: If unable to connect to the Tor controller.
        """
        return self.get_circuit_info(circuit_id).exit_country

    def measure_latency(
        self,
        url: str | None = None,
        samples: int = 3,
        timeout: float | None = None,
    ) -> float:
        """
        Measure request latency of the current circuit (median of N samples).

        Args:
            url: Endpoint to time (default: ``DEFAULT_LATENCY_URL``).
            samples: Number of timed requests (default: 3).
            timeout: Per-request timeout (default: ``DEFAULT_MEASURE_TIMEOUT``).

        Returns:
            Median round-trip latency in milliseconds.
        """
        session = self._session or self._create_session()
        try:
            return measure_latency(
                session,
                url or self.DEFAULT_LATENCY_URL,
                timeout or self.DEFAULT_MEASURE_TIMEOUT,
                samples=samples,
            )
        finally:
            if not self._session:
                session.close()

    def measure_throughput(
        self,
        url: str | None = None,
        timeout: float | None = None,
    ) -> float:
        """
        Measure download throughput of the current circuit in KB/s.

        Args:
            url: Endpoint returning a sizeable body
                (default: ``DEFAULT_THROUGHPUT_URL``).
            timeout: Request timeout (default: ``DEFAULT_MEASURE_TIMEOUT``).

        Returns:
            Download throughput in kilobytes per second.
        """
        session = self._session or self._create_session()
        try:
            return measure_throughput(
                session,
                url or self.DEFAULT_THROUGHPUT_URL,
                timeout or self.DEFAULT_MEASURE_TIMEOUT,
            )
        finally:
            if not self._session:
                session.close()

    def benchmark(
        self,
        latency_url: str | None = None,
        throughput_url: str | None = None,
        samples: int = 3,
    ) -> CircuitHealth:
        """
        Benchmark the current circuit's latency and throughput.

        Both measurements are best-effort: if one fails, its field is left
        None and the other is still reported.

        Args:
            latency_url: Override for the latency endpoint.
            throughput_url: Override for the throughput endpoint.
            samples: Number of latency samples (default: 3).

        Returns:
            A :class:`CircuitHealth` snapshot with ``measured_at`` set.
        """
        latency_ms: float | None = None
        throughput_kbps: float | None = None

        try:
            latency_ms = self.measure_latency(url=latency_url, samples=samples)
        except Exception as e:  # noqa: BLE001 - best-effort measurement
            logger.debug("Latency measurement failed: %s", e)

        try:
            throughput_kbps = self.measure_throughput(url=throughput_url)
        except Exception as e:  # noqa: BLE001 - best-effort measurement
            logger.debug("Throughput measurement failed: %s", e)

        return CircuitHealth(
            latency_ms=latency_ms,
            throughput_kbps=throughput_kbps,
            samples=samples,
            measured_at=time.time(),
        )

    def set_exit_nodes(
        self,
        countries: list[str] | None = None,
        fingerprints: list[str] | None = None,
        strict: bool = True,
    ) -> None:
        """
        Constrain which exit nodes Tor may use for new circuits.

        The constraint is applied to the running Tor process and persists for
        subsequent circuits until cleared with :meth:`reset_exit_nodes`. Call
        :meth:`rotate` (or :meth:`new_circuit`) afterwards to build a circuit
        that honours it.

        Args:
            countries: ISO country codes (each becomes ``{cc}``).
            fingerprints: Relay fingerprints (each becomes ``$FINGERPRINT``).
            strict: If True (default), Tor uses *only* matching exits
                (StrictNodes=1); if False, it prefers them but may fall back.

        Raises:
            ValueError: If neither countries nor fingerprints are given.
            TorConnectionError: If unable to connect to the Tor controller.
            ControlReplyError: If Tor rejects the constraint.
        """
        options = self._exit_options(countries, fingerprints, strict)
        with self._control() as controller:
            controller.set_options(options)
        logger.info(
            "Exit nodes constrained to: %s (strict=%s)", options["ExitNodes"], strict
        )

    def reset_exit_nodes(self) -> None:
        """
        Clear any exit-node constraint set by :meth:`set_exit_nodes`.

        Raises:
            TorConnectionError: If unable to connect to the Tor controller.
        """
        with self._control() as controller:
            controller.reset_conf("ExitNodes", "StrictNodes")
        logger.info("Exit node constraint cleared")

    def set_exit_country(self, country: str, strict: bool = True) -> None:
        """
        Constrain exits to a single country (convenience over set_exit_nodes).

        Args:
            country: ISO 2-letter country code (e.g. "us").
            strict: See :meth:`set_exit_nodes`.
        """
        self.set_exit_nodes(countries=[country], strict=strict)

    def new_circuit(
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
                fetching the public IP; raises if it cannot (e.g. the country
                has no usable exit nodes under StrictNodes).

        Returns:
            The new public IP if ``verify`` is True, else None.

        Raises:
            TorSessionError: If ``verify`` is True and no working circuit could
                be established with the requested constraints.
        """
        if exit_country or exit_fingerprint:
            self.set_exit_nodes(
                countries=[exit_country] if exit_country else None,
                fingerprints=[exit_fingerprint] if exit_fingerprint else None,
                strict=strict,
            )

        self.rotate()

        if not verify:
            return None

        try:
            return self.get_ip()
        except IPFetchError as e:
            raise self._no_working_circuit(e) from e

    @contextmanager
    def pinned_exit(
        self,
        countries: list[str] | None = None,
        fingerprints: list[str] | None = None,
        strict: bool = True,
    ) -> Iterator[Self]:
        """
        Context manager that pins the exit for its duration, then clears it.

        Applies the constraint, rotates to a matching circuit, yields, and on
        exit always puts back the exit constraint Tor had before the block
        (none, or the ``ExitNodes`` it was configured with) — so the pin never
        leaks past the block.

        Example:
            >>> with client.pinned_exit(countries=["de"]):
            ...     httpx.get(url, proxy=client.proxy_url)  # exits via DE

        Yields:
            The TorClient instance with a pinned exit.
        """
        previous = self._exit_settings()
        self.set_exit_nodes(
            countries=countries, fingerprints=fingerprints, strict=strict
        )
        try:
            self.rotate()
            yield self
        finally:
            if previous is None:
                self.reset_exit_nodes()
            else:
                with self._control() as controller:
                    controller.set_options(previous)

    def request(
        self,
        url: str,
        method: str = "GET",
        timeout: float | None = None,
        **kwargs: Any,
    ) -> httpx.Response:
        """
        Make an HTTP request through the Tor SOCKS proxy.

        Args:
            url: Target URL.
            method: HTTP method (default: "GET").
            timeout: Request timeout (default: ``IP_CHECK_TIMEOUT``).
            **kwargs: Passed through to ``httpx`` (``params``, ``headers``,
                ``json``, ``data``, ``content``, ``cookies``,
                ``follow_redirects``...). Proxy or transport overrides are
                rejected to preserve Tor routing.

        Returns:
            The ``httpx.Response`` (with ``impersonate``, a ``curl_cffi``
            response with the same core attributes).

        Raises:
            httpx.HTTPError: If the request fails (timeout, connection or TLS
                error...), with or without ``impersonate``.
            ValueError: If ``kwargs`` try to override the proxy.
        """
        kwargs, host, wait = self._prepare_request(url, kwargs, "TorClient.request")
        if wait > 0:
            logger.debug("Pacing %s: sleeping %.2fs", host, wait)
            time.sleep(wait)

        session = self._session or self._create_session()
        try:
            with httpx_errors(self.impersonate):
                response = session.request(
                    method, url, timeout=timeout or self.IP_CHECK_TIMEOUT, **kwargs
                )
            self._record_response(host, response)
            return response
        finally:
            if not self._session:
                session.close()

    def request_with_retry(
        self,
        url: str,
        method: str = "GET",
        max_rotations: int = 3,
        markers: Iterable[str] | None = None,
        statuses: Container[int] | None = None,
        timeout: float | None = None,
        **kwargs: Any,
    ) -> httpx.Response:
        """
        Request ``url``, rotating to a fresh exit when the response looks blocked.

        Detects Cloudflare/CAPTCHA challenges and block statuses (see
        :func:`tor_session_manager.blocking.detect_block`); on a block it rotates
        and retries, up to ``max_rotations`` times.

        Args:
            url: Target URL.
            method: HTTP method (default: "GET").
            max_rotations: Maximum exit rotations to attempt (default: 3).
            markers: Override challenge body markers.
            statuses: Override block HTTP statuses.
            timeout: Request timeout.
            **kwargs: Passed through to :meth:`request`.

        Returns:
            The first non-blocked ``httpx.Response``.

        Raises:
            BlockedResponseError: If still blocked after ``max_rotations``.
        """
        reason = None
        response = None
        for attempt in range(max_rotations + 1):
            response = self.request(url, method=method, timeout=timeout, **kwargs)
            reason = detect_block(response, markers=markers, statuses=statuses)
            if reason is None:
                return response
            if attempt < max_rotations:
                logger.info("Response blocked (%s); rotating exit and retrying", reason)
                self.rotate()

        raise self._still_blocked(max_rotations, reason, response)

    def is_exit_blocklisted(self, url: str) -> str | None:
        """
        Check whether the current exit appears blocked when fetching ``url``.

        Args:
            url: A URL to probe.

        Returns:
            The block reason string, or None if the response does not look
            blocked.
        """
        return detect_block(self.request(url))

    def circuit_pool(self, size: int = 3) -> "CircuitPool":
        """
        Create a :class:`CircuitPool` of isolated circuits bound to this client.

        Args:
            size: Number of circuit lanes to maintain (default: 3).

        Returns:
            A new (unbuilt) ``CircuitPool``. Call ``.build().benchmark()`` and
            then ``.pin_fastest()`` to select the best lane.
        """
        from .pool import CircuitPool

        return CircuitPool(self, size=size)


def rotate_and_get_ip(
    control_port: int = TorClient.DEFAULT_CONTROL_PORT,
    socks_port: int = TorClient.DEFAULT_SOCKS_PORT,
) -> str:
    """
    Convenience function to rotate circuit and return new IP.

    Args:
        control_port: Tor control port
        socks_port: Tor SOCKS port

    Returns:
        The new public IP address.
    """
    with TorClient(control_port=control_port, socks_port=socks_port) as client:
        client.rotate()
        return client.get_ip()
