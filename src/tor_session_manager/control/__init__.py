"""
Tor control port: a small, dependency-free client.

Covers what this library needs — authentication (NULL, password, SAFECOOKIE,
COOKIE), ``GETINFO``, ``SIGNAL``, ``SETCONF``/``RESETCONF``, circuit listing,
consensus lookups — for both blocking and asyncio code, plus launching a managed
Tor process. ``backend="stem"`` keeps the previous stem-based implementation
available for blocking code; it is deprecated and will be removed.
"""

import importlib.util
import warnings
from typing import Any

from ._async import AsyncController
from ._process import launch_tor
from ._protocol import CircuitStatus, RelayStatus, StreamStatus
from ._sync import DEFAULT_TIMEOUT, Controller

BACKENDS = ("native", "stem")

__all__ = [
    "BACKENDS",
    "DEFAULT_TIMEOUT",
    "AsyncController",
    "CircuitStatus",
    "Controller",
    "RelayStatus",
    "StreamStatus",
    "launch_tor",
    "open_controller",
    "open_async_controller",
]


def check_backend(backend: str) -> str:
    """Validate a backend name; ``"stem"`` warns and must be installed."""
    if backend not in BACKENDS:
        raise ValueError(f"control_backend must be one of {BACKENDS}, not {backend!r}")
    if backend == "stem":
        if importlib.util.find_spec("stem") is None:
            raise ImportError(
                'control_backend="stem" requires the optional extra: '
                "pip install 'tor-session-manager[stem]'"
            )
        warnings.warn(
            'control_backend="stem" is deprecated and will be removed in a '
            "future release; the default native backend replaces it",
            DeprecationWarning,
            stacklevel=3,
        )
    return backend


def open_controller(
    port: int,
    password: str | None = None,
    backend: str = "native",
    timeout: float | None = DEFAULT_TIMEOUT,
    address: str = "127.0.0.1",
    socket_path: str | None = None,
) -> Any:
    """Connect to a control port and authenticate; returns a controller.

    The connection goes to ``address:port`` (localhost by default), or to the
    Unix socket at ``socket_path`` when one is given.
    """
    if backend not in BACKENDS:
        check_backend(backend)
    if backend == "stem":
        from stem.control import Controller as StemController

        if socket_path is not None:
            stem_controller = StemController.from_socket_file(path=socket_path)
        else:
            stem_controller = StemController.from_port(address=address, port=port)
        try:
            if password is not None:
                stem_controller.authenticate(password=password)
            else:
                stem_controller.authenticate()
        except BaseException:
            stem_controller.close()
            raise
        return stem_controller

    if socket_path is not None:
        controller = Controller.from_socket(socket_path, timeout=timeout)
    else:
        controller = Controller.from_port(address=address, port=port, timeout=timeout)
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
    address: str = "127.0.0.1",
    socket_path: str | None = None,
) -> AsyncController:
    """Async counterpart of :func:`open_controller` (native backend only)."""
    if socket_path is not None:
        controller = await AsyncController.from_socket(socket_path, timeout=timeout)
    else:
        controller = await AsyncController.from_port(
            address=address, port=port, timeout=timeout
        )
    try:
        await controller.authenticate(password)
    except BaseException:
        await controller.close()
        raise
    return controller
