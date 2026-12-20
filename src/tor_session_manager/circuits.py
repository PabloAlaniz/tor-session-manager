"""
Circuit introspection helpers.

Turns the raw circuit objects returned by ``stem`` into small, friendly
dataclasses that expose which relays make up a circuit and where its exit
node is located. This is the visibility foundation that later sprints
(exit selection, quality measurement, best-circuit pooling) build on.
"""

import logging
from dataclasses import asdict, dataclass, field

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
    build_flags: tuple | None = None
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

    def as_dict(self) -> dict:
        """A JSON-serializable dict of this circuit (recurses into ``path``)."""
        data = asdict(self)
        data["exit_country"] = self.exit_country
        return data


def _resolve_relay(controller, fingerprint: str, nickname: str | None) -> RelayInfo:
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


def parse_circuit(controller, circuit) -> CircuitInfo:
    """
    Convert a stem circuit object into a :class:`CircuitInfo`.

    Only the exit relay's address/country are resolved (the expensive
    lookups), since that is what callers care about; intermediate hops keep
    just their fingerprint/nickname from the circuit path.

    Args:
        controller: An authenticated stem ``Controller``.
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

    created = getattr(circuit, "created", None)
    if created is not None and not isinstance(created, str):
        created = created.isoformat()  # stem hands back a datetime

    return CircuitInfo(
        id=circuit.id,
        status=circuit.status,
        purpose=getattr(circuit, "purpose", None),
        path=path,
        build_flags=getattr(circuit, "build_flags", None),
        created=created,
    )
