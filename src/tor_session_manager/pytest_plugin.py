"""
Pytest plugin: a ``tor_client`` fixture.

Registered via the ``pytest11`` entry point, so installing the package makes the
fixture available in any test suite. The fixture skips the test if Tor is not
running/ready, so suites don't hard-fail in environments without Tor.
"""

from collections.abc import Iterator

import pytest

from .client import TorClient
from .exceptions import TorConnectionError


@pytest.fixture
def tor_client() -> Iterator[TorClient]:
    """Yield a ready :class:`TorClient`, or skip if Tor is unavailable."""
    client = TorClient()
    try:
        ready = client.is_ready()
    except TorConnectionError as error:
        pytest.skip(f"Tor rejected the control connection: {error}")
    if not ready:
        pytest.skip("Tor is not running/ready; skipping Tor-dependent test")
    with client:
        yield client
