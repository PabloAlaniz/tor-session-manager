# Exceptions

| Exception | Description |
|-----------|-------------|
| `TorSessionError` | Base exception for everything the library raises |
| `TorConnectionError` | There is no usable connection to the control port |
| `TorNotReadyError` | Tor isn't running or hasn't finished bootstrapping |
| `TorLaunchError` | A Tor launched by the library didn't start or never finished bootstrapping (also an `OSError`) |
| `IPFetchError` | The public IP can't be determined |
| `AllIPCheckersFailedError` | All the IP checking services failed (subclass of `IPFetchError`) |
| `BlockedResponseError` | The response was still blocked after exhausting the exit rotations |
| `BridgeConfigError` | Invalid bridge line or missing pluggable transport binary |
| `ControllerError` | Base for control port errors |
| `ControlSocketError` | Dropped connection, timeout, or the port doesn't speak the control protocol (also a `TorConnectionError`) |
| `ControlAuthError` | Tor rejected the authentication, or there is no usable authentication method (also a `TorConnectionError`) |
| `ControlReplyError` | Tor understood the command and rejected it; the code is in `.code` |

`except TorConnectionError` covers problems reaching the control port or authenticating.
A rejected command (`ControlReplyError`: an unknown option, an invalid value) is not a
connection problem, so it doesn't fall under it; for any control port error use
`except ControllerError`.

Network errors from requests are `httpx` exceptions (`httpx.TimeoutException`,
`httpx.ConnectError`, etc., all under `httpx.HTTPError`), with `impersonate` too: the
`curl_cffi` ones are converted to their `httpx` equivalent and the original is kept in `__cause__`.
Invalid arguments raise `ValueError`.
