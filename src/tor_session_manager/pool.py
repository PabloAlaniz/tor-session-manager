"""
Circuit pool with best-circuit selection.

Keeps several Tor circuits alive in parallel, benchmarks them, and lets you use
the fastest — dropping slow or blocked ones.

Each "lane" in the pool is an ``httpx.Client`` carrying a distinct SOCKS
username/password. Tor's ``IsolateSOCKSAuth`` (on by default) routes streams
with different SOCKS credentials over *different* circuits, so each lane is an
independent circuit over the same SOCKS port — no control-port stream
attachment needed.
"""

import logging
import secrets
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self

import httpx

from .ip_checkers import fetch_ip_with_fallback
from .quality import CircuitHealth, measure_latency, measure_throughput
from .transport import SOCKS_HOST, make_client, proxies_dict, proxy_url

if TYPE_CHECKING:
    from .client import TorClient

logger = logging.getLogger(__name__)


@dataclass
class PooledCircuit:
    """One isolated circuit lane in a :class:`CircuitPool`."""

    name: str
    session: httpx.Client
    health: CircuitHealth | None = None
    exit_ip: str | None = None
    proxy_url: str = ""

    @property
    def proxies(self) -> dict[str, str]:
        """This lane's proxy as a ``requests``-style mapping."""
        return proxies_dict(self.proxy_url)


def _sort_key(circuit: PooledCircuit) -> tuple[float, float]:
    """Rank key: lower latency first, higher throughput as tiebreak."""
    health = circuit.health
    latency = (
        health.latency_ms
        if health is not None and health.latency_ms is not None
        else float("inf")
    )
    throughput = (
        health.throughput_kbps
        if health is not None and health.throughput_kbps is not None
        else 0.0
    )
    return (latency, -throughput)


class CircuitPool:
    """
    A pool of isolated Tor circuits with best-circuit selection.

    Example:
        >>> with client.circuit_pool(size=4) as pool:
        ...     pool.build().benchmark()
        ...     best = pool.pin_fastest()
        ...     httpx.get(url, proxy=pool.pinned_proxy_url)
    """

    def __init__(self, client: "TorClient", size: int = 3) -> None:
        """
        Args:
            client: The :class:`TorClient` this pool belongs to (used for the
                SOCKS port and measurement defaults).
            size: Number of circuit lanes to maintain.
        """
        self.client = client
        self.size = size
        self.circuits: list[PooledCircuit] = []
        self.pinned: PooledCircuit | None = None
        self._counter = 0
        # Tor shares a circuit between connections with the same SOCKS
        # credentials, whoever opens them. A random part keeps this pool's
        # lanes apart from any other pool or process using the same Tor.
        self._isolation = secrets.token_hex(8)
        # Guards the lane list and the pin, so a pool can be shared by threads.
        self._lock = threading.RLock()

    def _new_lane(self) -> PooledCircuit:
        """Create a new lane with a unique SOCKS credential (fresh circuit)."""
        with self._lock:
            self._counter += 1
            name = f"tsm{self._counter}"
        url = proxy_url(
            self.client.socks_port,
            username=f"{name}-{self._isolation}",
            password=secrets.token_hex(16),
            host=getattr(self.client, "socks_host", SOCKS_HOST),
        )
        session = make_client(
            url,
            verify=getattr(self.client, "verify", True),
            impersonate=getattr(self.client, "impersonate", None),
        )
        return PooledCircuit(name=name, session=session, proxy_url=url)

    def build(self) -> Self:
        """Create ``size`` fresh lanes, replacing any existing ones."""
        with self._lock:
            self.close()
            self.circuits = [self._new_lane() for _ in range(self.size)]
            self.pinned = None
            logger.info("Built circuit pool with %d lanes", len(self.circuits))
        return self

    def benchmark(
        self,
        latency_url: str | None = None,
        throughput_url: str | None = None,
        samples: int = 3,
    ) -> Self:
        """
        Benchmark every lane, populating each one's ``health`` and ``exit_ip``.

        Lanes are measured in parallel, one thread each: they are independent
        circuits, so the whole pool takes about as long as its slowest lane.
        Measurements are best-effort per lane: a failing metric is left None.
        """
        latency_url = latency_url or self.client.DEFAULT_LATENCY_URL
        throughput_url = throughput_url or self.client.DEFAULT_THROUGHPUT_URL
        timeout = self.client.DEFAULT_MEASURE_TIMEOUT

        def measure(circuit: PooledCircuit) -> None:
            latency_ms: float | None = None
            throughput_kbps: float | None = None
            try:
                latency_ms = measure_latency(
                    circuit.session, latency_url, timeout, samples=samples
                )
            except Exception as e:  # noqa: BLE001 - best-effort
                logger.debug("Lane %s latency failed: %s", circuit.name, e)
            try:
                throughput_kbps = measure_throughput(
                    circuit.session, throughput_url, timeout
                )
            except Exception as e:  # noqa: BLE001 - best-effort
                logger.debug("Lane %s throughput failed: %s", circuit.name, e)

            circuit.health = CircuitHealth(
                latency_ms=latency_ms,
                throughput_kbps=throughput_kbps,
                samples=samples,
            )

            try:
                circuit.exit_ip = fetch_ip_with_fallback(circuit.session, timeout)
            except Exception as e:  # noqa: BLE001 - best-effort
                logger.debug("Lane %s exit IP failed: %s", circuit.name, e)

        with self._lock:
            lanes = list(self.circuits)
        if lanes:
            with ThreadPoolExecutor(
                max_workers=len(lanes), thread_name_prefix="tsm-lane"
            ) as executor:
                list(executor.map(measure, lanes))
        return self

    def ranked(self) -> list[PooledCircuit]:
        """Lanes ordered best-first (lowest latency, highest throughput)."""
        with self._lock:
            return sorted(self.circuits, key=_sort_key)

    def fastest(self) -> PooledCircuit | None:
        """The best lane, or None if the pool is empty."""
        ranked = self.ranked()
        return ranked[0] if ranked else None

    def pin_fastest(self) -> PooledCircuit | None:
        """Pin the fastest lane as the active circuit and return it."""
        with self._lock:
            pinned = self.pinned = self.fastest()
        if pinned is not None:
            logger.info("Pinned fastest lane %s (exit %s)", pinned.name, pinned.exit_ip)
        return pinned

    @property
    def pinned_proxies(self) -> dict[str, str] | None:
        """``requests``-style proxy mapping of the pinned lane, or None."""
        pinned = self.pinned
        return pinned.proxies if pinned else None

    @property
    def pinned_proxy_url(self) -> str | None:
        """Proxy URL of the pinned lane (for ``httpx``), or None."""
        pinned = self.pinned
        return pinned.proxy_url if pinned else None

    def drop(self, circuit: PooledCircuit) -> PooledCircuit:
        """
        Discard a lane and replace it with a fresh one (new circuit).

        Args:
            circuit: The lane to drop.

        Returns:
            The new replacement lane.

        Raises:
            ValueError: If the lane is not part of this pool.
        """
        with self._lock:
            if circuit not in self.circuits:
                raise ValueError("Circuit is not part of this pool")

            index = self.circuits.index(circuit)
            if self.pinned is circuit:
                self.pinned = None

            replacement = self._new_lane()
            self.circuits[index] = replacement
        circuit.session.close()
        logger.info("Dropped lane %s, replaced with %s", circuit.name, replacement.name)
        return replacement

    def prune(self, keep: int = 1) -> None:
        """Drop all but the best ``keep`` lanes (by rank)."""
        with self._lock:
            survivors = self.ranked()[:keep]
            dropped = [c for c in self.circuits if c not in survivors]
            if self.pinned in dropped:
                self.pinned = None
            self.circuits = survivors
        for circuit in dropped:
            circuit.session.close()

    def close(self) -> None:
        """Close all lane sessions."""
        with self._lock:
            lanes, self.circuits = self.circuits, []
            self.pinned = None
        for circuit in lanes:
            circuit.session.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
