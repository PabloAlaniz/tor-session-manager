"""
Custom exceptions for Tor Session Manager.
"""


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
    """Raised when a request stays blocked after exhausting exit rotations."""

    def __init__(self, message, reason=None, response=None):
        super().__init__(message)
        self.reason = reason
        self.response = response


class BridgeConfigError(TorSessionError):
    """Raised for an invalid bridge line or a missing pluggable transport."""

    pass


class ControllerError(TorConnectionError):
    """Base class for errors talking to Tor's control port."""

    pass


class ControlSocketError(ControllerError):
    """The control connection failed, timed out, closed, or is not a Tor controller."""

    pass


class ControlAuthError(ControllerError):
    """Tor rejected authentication, or no usable authentication method exists."""

    pass


class ControlReplyError(ControllerError):
    """Tor answered a control command with an error status."""

    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code
