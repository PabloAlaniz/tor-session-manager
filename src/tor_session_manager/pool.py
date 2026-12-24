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
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self

import httpx

from .ip_checkers import fetch_ip_with_fallback
from .quality import CircuitHealth, measure_latency, measure_throughput
from .transport import make_client, proxies_dict, proxy_url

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

    def _new_lane(self) -> PooledCircuit:
        """Create a new lane with a unique SOCKS credential (fresh circuit)."""
        self._counter += 1
        name = f"tsm{self._counter}"
        url = proxy_url(
            self.client.socks_port,
            username=f"{name}-{self._isolation}",
            password=secrets.token_hex(16),
        )
        session = make_client(
            url,
            verify=getattr(self.client, "verify", True),
            impersonate=getattr(self.client, "impersonate", None),
        )
        return PooledCircuit(name=name, session=session, proxy_url=url)

    def build(self) -> Self:
        """Create ``size`` fresh lanes, replacing any existing ones."""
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

        Measurements are best-effort per lane: a failing metric is left None.
        """
        latency_url = latency_url or self.client.DEFAULT_LATENCY_URL
        throughput_url = throughput_url or self.client.DEFAULT_THROUGHPUT_URL
        timeout = self.client.DEFAULT_MEASURE_TIMEOUT

        for circuit in self.circuits:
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

        return self

    def ranked(self) -> list[PooledCircuit]:
        """Lanes ordered best-first (lowest latency, highest throughput)."""
        return sorted(self.circuits, key=_sort_key)

    def fastest(self) -> PooledCircuit | None:
        """The best lane, or None if the pool is empty."""
        ranked = self.ranked()
        return ranked[0] if ranked else None

    def pin_fastest(self) -> PooledCircuit | None:
        """Pin the fastest lane as the active circuit and return it."""
        self.pinned = self.fastest()
        if self.pinned is not None:
            logger.info(
                "Pinned fastest lane %s (exit %s)",
                self.pinned.name,
                self.pinned.exit_ip,
            )
        return self.pinned

    @property
    def pinned_proxies(self) -> dict[str, str] | None:
        """``requests``-style proxy mapping of the pinned lane, or None."""
        return self.pinned.proxies if self.pinned else None

    @property
    def pinned_proxy_url(self) -> str | None:
        """Proxy URL of the pinned lane (for ``httpx``), or None."""
        return self.pinned.proxy_url if self.pinned else None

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
        if circuit not in self.circuits:
            raise ValueError("Circuit is not part of this pool")

        index = self.circuits.index(circuit)
        circuit.session.close()
        if self.pinned is circuit:
            self.pinned = None

        replacement = self._new_lane()
        self.circuits[index] = replacement
        logger.info("Dropped lane %s, replaced with %s", circuit.name, replacement.name)
        return replacement

    def prune(self, keep: int = 1) -> None:
        """Drop all but the best ``keep`` lanes (by rank)."""
        survivors = self.ranked()[:keep]
        for circuit in list(self.circuits):
            if circuit not in survivors:
                circuit.session.close()
                if self.pinned is circuit:
                    self.pinned = None
        self.circuits = survivors

    def close(self) -> None:
        """Close all lane sessions."""
        for circuit in self.circuits:
            circuit.session.close()
        self.circuits = []
        self.pinned = None

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
