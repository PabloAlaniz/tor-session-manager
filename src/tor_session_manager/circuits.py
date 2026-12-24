"""
Circuit introspection helpers.

Turns the raw circuit entries reported by the control port into small,
friendly dataclasses that expose which relays make up a circuit and where its
exit node is located.
"""

import logging
from dataclasses import asdict, dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class RelayInfo:
    """A single relay (hop) in a Tor circuit."""

    fingerprint: str
    nickname: str | None = None
    address: str | None = None
    country: str | None = None


@dataclass(slots=True)
class CircuitInfo:
    """A snapshot of a Tor circuit and its relays."""

    id: str
    status: str
    purpose: str | None
    path: list[RelayInfo] = field(default_factory=list)
    build_flags: tuple[str, ...] | None = None
    created: str | None = None

    @property
    def exit_relay(self) -> RelayInfo | None:
        """The last hop of the circuit (the exit node), or None if empty."""
        return self.path[-1] if self.path else None

    @property
    def exit_country(self) -> str | None:
        """Country code of the exit relay, if resolved."""
        exit_relay = self.exit_relay
        return exit_relay.country if exit_relay else None

    def as_dict(self) -> dict[str, Any]:
        """A JSON-serializable dict of this circuit (recurses into ``path``)."""
        data = asdict(self)
        data["exit_country"] = self.exit_country
        return data


def _resolve_relay(
    controller: Any, fingerprint: str, nickname: str | None
) -> RelayInfo:
    """
    Build a RelayInfo, best-effort resolving the relay's address and country.

    Lookups are tolerant: if the consensus entry or the GeoIP lookup is
    unavailable, the corresponding field stays None instead of raising.
    """
    address: str | None = None
    country: str | None = None

    try:
        status_entry = controller.get_network_status(fingerprint)
        address = getattr(status_entry, "address", None)
        if not nickname:
            nickname = getattr(status_entry, "nickname", None)
    except Exception as e:  # noqa: BLE001 - resolution is best-effort
        logger.debug("Could not resolve network status for %s: %s", fingerprint, e)

    if address:
        try:
            country = controller.get_info(f"ip-to-country/{address}")
        except Exception as e:  # noqa: BLE001 - GeoIP is best-effort
            logger.debug("Could not resolve country for %s: %s", address, e)

    return RelayInfo(
        fingerprint=fingerprint,
        nickname=nickname,
        address=address,
        country=country,
    )


async def _resolve_relay_async(
    controller: Any, fingerprint: str, nickname: str | None
) -> RelayInfo:
    """Async :func:`_resolve_relay`, for an asyncio controller."""
    address: str | None = None
    country: str | None = None

    try:
        status_entry = await controller.get_network_status(fingerprint)
        address = getattr(status_entry, "address", None)
        if not nickname:
            nickname = getattr(status_entry, "nickname", None)
    except Exception as e:  # noqa: BLE001 - resolution is best-effort
        logger.debug("Could not resolve network status for %s: %s", fingerprint, e)

    if address:
        try:
            country = await controller.get_info(f"ip-to-country/{address}")
        except Exception as e:  # noqa: BLE001 - GeoIP is best-effort
            logger.debug("Could not resolve country for %s: %s", address, e)

    return RelayInfo(
        fingerprint=fingerprint,
        nickname=nickname,
        address=address,
        country=country,
    )


def _circuit_info(circuit: Any, path: list[RelayInfo]) -> CircuitInfo:
    created = getattr(circuit, "created", None)
    if created is not None and not isinstance(created, str):
        created = created.isoformat()  # some backends hand back a datetime

    return CircuitInfo(
        id=circuit.id,
        status=circuit.status,
        purpose=getattr(circuit, "purpose", None),
        path=path,
        build_flags=getattr(circuit, "build_flags", None),
        created=created,
    )


async def parse_circuit_async(controller: Any, circuit: Any) -> CircuitInfo:
    """Async :func:`parse_circuit`, for an asyncio controller."""
    path = [
        RelayInfo(fingerprint=fingerprint, nickname=nickname)
        for fingerprint, nickname in list(getattr(circuit, "path", []) or [])
    ]
    if path:
        path[-1] = await _resolve_relay_async(
            controller, path[-1].fingerprint, path[-1].nickname
        )
    return _circuit_info(circuit, path)


def parse_circuit(controller: Any, circuit: Any) -> CircuitInfo:
    """
    Convert a circuit entry from the control port into a :class:`CircuitInfo`.

    Only the exit relay's address/country are resolved (the expensive
    lookups), since that is what callers care about; intermediate hops keep
    just their fingerprint/nickname from the circuit path.

    Args:
        controller: An authenticated controller.
        circuit: A circuit object from ``controller.get_circuits()`` with
            ``.id``, ``.status``, ``.purpose``, ``.path``, ``.build_flags``
            and ``.created`` attributes.

    Returns:
        A populated :class:`CircuitInfo`.
    """
    raw_path = list(getattr(circuit, "path", []) or [])
    path: list[RelayInfo] = []

    for index, hop in enumerate(raw_path):
        fingerprint, nickname = hop
        is_exit = index == len(raw_path) - 1
        if is_exit:
            path.append(_resolve_relay(controller, fingerprint, nickname))
        else:
            path.append(RelayInfo(fingerprint=fingerprint, nickname=nickname))

    return _circuit_info(circuit, path)
