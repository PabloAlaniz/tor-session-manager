"""
Circuit quality measurement.

Measures how good the *current* circuit is at the application level (through
the Tor SOCKS proxy): request latency and download throughput. Circuit
selection and the circuit pool use these numbers to prefer fast circuits and
drop slow ones.

The functions here are pure: they take an HTTP client (typically the
Tor-proxied ``httpx`` one) so they can be unit-tested without a running Tor
daemon. Each has an ``_async`` twin for ``httpx.AsyncClient``.
"""

import logging
import statistics
import time
from dataclasses import asdict, dataclass
from typing import Any

import httpx

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class CircuitHealth:
    """A snapshot of measured circuit quality."""

    latency_ms: float | None = None
    throughput_kbps: float | None = None
    samples: int = 0
    measured_at: float | None = None

    @property
    def ok(self) -> bool:
        """True if at least one metric was resolved."""
        return self.latency_ms is not None or self.throughput_kbps is not None

    def as_dict(self) -> dict[str, Any]:
        """A JSON-serializable dict of this snapshot (includes ``ok``)."""
        data = asdict(self)
        data["ok"] = self.ok
        return data


def measure_latency(
    session: httpx.Client, url: str, timeout: float, samples: int = 3
) -> float:
    """
    Measure request latency through ``session`` as the median of N samples.

    Args:
        session: An HTTP client (typically Tor-proxied).
        url: A lightweight endpoint to time.
        timeout: Per-request timeout in seconds.
        samples: Number of timed requests to take (default: 3). The median is
            returned so a single slow/fast outlier does not dominate.

    Returns:
        The median round-trip latency in milliseconds.
    """
    if samples < 1:
        raise ValueError("samples must be >= 1")

    timings = []
    for _ in range(samples):
        start = time.perf_counter()
        response = session.get(url, timeout=timeout)
        response.raise_for_status()
        elapsed_ms = (time.perf_counter() - start) * 1000
        timings.append(elapsed_ms)

    latency = statistics.median(timings)
    logger.debug("Measured latency: %.1f ms (%d samples)", latency, samples)
    return latency


def measure_throughput(session: httpx.Client, url: str, timeout: float) -> float:
    """
    Measure download throughput through ``session`` in KB/s.

    Downloads the body at ``url`` (expected to be a known, fixed size) and
    divides the number of bytes received by the elapsed time.

    Args:
        session: An HTTP client (typically Tor-proxied).
        url: An endpoint returning a sizeable body (e.g. a fixed-size blob).
        timeout: Request timeout in seconds.

    Returns:
        The download throughput in kilobytes per second.
    """
    start = time.perf_counter()
    response = session.get(url, timeout=timeout)
    response.raise_for_status()
    return _throughput(len(response.content), time.perf_counter() - start)


async def measure_latency_async(
    session: httpx.AsyncClient, url: str, timeout: float, samples: int = 3
) -> float:
    """Async :func:`measure_latency`, for an ``httpx.AsyncClient``."""
    if samples < 1:
        raise ValueError("samples must be >= 1")

    timings = []
    for _ in range(samples):
        start = time.perf_counter()
        response = await session.get(url, timeout=timeout)
        response.raise_for_status()
        timings.append((time.perf_counter() - start) * 1000)
    return statistics.median(timings)


async def measure_throughput_async(
    session: httpx.AsyncClient, url: str, timeout: float
) -> float:
    """Async :func:`measure_throughput`, for an ``httpx.AsyncClient``."""
    start = time.perf_counter()
    response = await session.get(url, timeout=timeout)
    response.raise_for_status()
    return _throughput(len(response.content), time.perf_counter() - start)


def _throughput(num_bytes: int, elapsed: float) -> float:
    if elapsed <= 0:
        # Sub-resolution timing; avoid division by zero.
        logger.debug("Throughput measurement had non-positive elapsed time")
        return 0.0

    throughput = num_bytes / elapsed / 1024
    logger.debug(
        "Measured throughput: %.1f KB/s (%d bytes in %.3fs)",
        throughput,
        num_bytes,
        elapsed,
    )
    return throughput
