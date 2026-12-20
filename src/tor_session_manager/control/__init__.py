"""
Tor control port: a small, dependency-free client.

Covers what this library needs — authentication (NULL, password, SAFECOOKIE,
COOKIE), ``GETINFO``, ``SIGNAL``, ``SETCONF``/``RESETCONF``, circuit listing,
consensus lookups — for both blocking and asyncio code, plus launching a managed
Tor process. ``backend="stem"`` keeps the previous stem-based implementation
available while this one settles.
"""

from typing import Any

from ._async import AsyncController
from ._process import launch_tor
from ._protocol import CircuitStatus, RelayStatus
from ._sync import DEFAULT_TIMEOUT, Controller

BACKENDS = ("native", "stem")

__all__ = [
    "BACKENDS",
    "DEFAULT_TIMEOUT",
    "AsyncController",
    "CircuitStatus",
    "Controller",
    "RelayStatus",
    "launch_tor",
    "open_controller",
    "open_async_controller",
]


def check_backend(backend: str) -> str:
    if backend not in BACKENDS:
        raise ValueError(f"control_backend must be one of {BACKENDS}, not {backend!r}")
    return backend


def open_controller(
    port: int,
    password: str | None = None,
    backend: str = "native",
    timeout: float | None = DEFAULT_TIMEOUT,
) -> Any:
    """Connect to ``port`` on localhost and authenticate; returns a controller."""
    if check_backend(backend) == "stem":
        from stem.control import Controller as StemController

        stem_controller = StemController.from_port(port=port)
        try:
            if password:
                stem_controller.authenticate(password=password)
            else:
                stem_controller.authenticate()
        except BaseException:
            stem_controller.close()
            raise
        return stem_controller

    controller = Controller.from_port(port=port, timeout=timeout)
    try:
        controller.authenticate(password)
    except BaseException:
        controller.close()
        raise
    return controller


async def open_async_controller(
    port: int,
    password: str | None = None,
    timeout: float | None = DEFAULT_TIMEOUT,
) -> AsyncController:
    """Async counterpart of :func:`open_controller` (native backend only)."""
    controller = await AsyncController.from_port(port=port, timeout=timeout)
    try:
        await controller.authenticate(password)
    except BaseException:
        await controller.close()
        raise
    return controller
