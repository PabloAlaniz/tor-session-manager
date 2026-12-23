"""
Tor Session Manager - Programmatic Tor circuit rotation for Python.

A lightweight library for managing Tor sessions and rotating circuits,
designed for ethical web scraping, security research, and privacy testing.
"""

from .aio import AsyncResponse, TorClientAsync
from .blocking import detect_block
from .bridges import Bridge, build_bridge_config, launch_bridged_tor, parse_bridge_line
from .circuits import CircuitInfo, RelayInfo
from .client import TorClient, rotate_and_get_ip
from .exceptions import (
    AllIPCheckersFailedError,
    BlockedResponseError,
    BridgeConfigError,
    ControlAuthError,
    ControllerError,
    ControlReplyError,
    ControlSocketError,
    IPFetchError,
    TorConnectionError,
    TorLaunchError,
    TorNotReadyError,
    TorSessionError,
)
from .fingerprint import BROWSER_PROFILES, HeaderProfile, HeaderRotator
from .pacing import RateLimiter
from .pool import CircuitPool, PooledCircuit
from .quality import CircuitHealth

__version__ = "1.11.0"  # x-release-please-version
__author__ = "Pablo Alaniz"
__email__ = "pablo@culturainteractiva.com"

__all__ = [
    "TorClient",
    "rotate_and_get_ip",
    "CircuitInfo",
    "RelayInfo",
    "CircuitHealth",
    "CircuitPool",
    "PooledCircuit",
    "TorClientAsync",
    "AsyncResponse",
    "detect_block",
    "Bridge",
    "parse_bridge_line",
    "build_bridge_config",
    "launch_bridged_tor",
    "HeaderProfile",
    "HeaderRotator",
    "BROWSER_PROFILES",
    "RateLimiter",
    "TorSessionError",
    "TorConnectionError",
    "TorNotReadyError",
    "TorLaunchError",
    "IPFetchError",
    "AllIPCheckersFailedError",
    "BlockedResponseError",
    "BridgeConfigError",
    "ControllerError",
    "ControlSocketError",
    "ControlAuthError",
    "ControlReplyError",
]
