"""
Custom exceptions for Tor Session Manager.

Everything the library raises on its own derives from :class:`TorSessionError`::

    TorSessionError
    ├── TorConnectionError          no usable connection to the control port
    ├── ControllerError             anything from the control port
    │   ├── ControlSocketError      (also a TorConnectionError)
    │   ├── ControlAuthError        (also a TorConnectionError)
    │   └── ControlReplyError       Tor refused a command
    ├── TorNotReadyError
    ├── TorLaunchError              (also an OSError)
    ├── IPFetchError
    │   └── AllIPCheckersFailedError
    ├── BlockedResponseError
    └── BridgeConfigError

HTTP failures of a request (timeouts, refused connections, TLS errors) are not
wrapped: they are ``httpx`` exceptions, all under ``httpx.HTTPError``. Invalid
arguments raise ``ValueError``.
"""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import httpx


class TorSessionError(Exception):
    """Base exception for Tor Session Manager."""

    pass


class TorConnectionError(TorSessionError):
    """Raised when unable to connect to Tor controller."""

    pass


class TorNotReadyError(TorSessionError):
    """Raised when Tor is not fully bootstrapped."""

    pass


class IPFetchError(TorSessionError):
    """Raised when unable to determine public IP."""

    pass


class AllIPCheckersFailedError(IPFetchError):
    """Raised when every configured IP checker endpoint fails."""

    pass


class BlockedResponseError(TorSessionError):
    """Raised when a request stays blocked after exhausting exit rotations.

    ``reason`` is what :func:`detect_block` reported for the last attempt and
    ``response`` is that last response.
    """

    def __init__(
        self,
        message: str,
        reason: str | None = None,
        response: "httpx.Response | None" = None,
    ) -> None:
        super().__init__(message)
        self.reason = reason
        self.response = response


class BridgeConfigError(TorSessionError):
    """Raised for an invalid bridge line or a missing pluggable transport."""

    pass


class TorLaunchError(TorSessionError, OSError):
    """A managed Tor process could not start, exited early, or did not bootstrap."""

    pass


class ControllerError(TorSessionError):
    """Base class for errors talking to Tor's control port."""

    pass


class ControlSocketError(ControllerError, TorConnectionError):
    """The control connection failed, timed out, closed, or is not a Tor controller."""

    pass


class ControlAuthError(ControllerError, TorConnectionError):
    """Tor rejected authentication, or no usable authentication method exists."""

    pass


class ControlReplyError(ControllerError):
    """Tor answered a control command with an error status.

    The connection itself works: Tor understood the command and refused it (an
    unknown option, an invalid value...). ``code`` is the reply's status code.
    """

    def __init__(self, message: str, code: str | None = None) -> None:
        super().__init__(message)
        self.code = code
