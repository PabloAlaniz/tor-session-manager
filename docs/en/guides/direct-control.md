# Using the control port directly

`TorClient` covers the usual cases. For everything else the control port offers,
`tor_session_manager.control` exposes the client the library uses internally: no dependencies,
with a blocking version and another one for asyncio.

## Connecting

`open_controller()` connects to the port on `127.0.0.1` and authenticates (with `address=` it goes
to another host, and with `socket_path=` to a Unix control socket):

```python
from tor_session_manager.control import open_controller

with open_controller(9051) as controller:
    print(controller.get_info("version"))
    controller.signal("NEWNYM")
```

With a password: `open_controller(9051, password="...")`. In asyncio:

```python
import asyncio
from tor_session_manager.control import open_async_controller


async def main():
    async with await open_async_controller(9051) as controller:
        print(await controller.get_info("status/bootstrap-phase"))


asyncio.run(main())
```

For another address, or to separate connecting from authenticating, there are the classes:

```python
from tor_session_manager.control import Controller

controller = Controller.from_port(address="127.0.0.1", port=9051, timeout=10)
controller.authenticate()  # or authenticate("password")
...
controller.close()
```

`timeout` bounds the connection and the wait for each reply.

## Operations

`Controller` and `AsyncController` have the same methods; in the latter they are coroutines.

| Method | What it does |
|---|---|
| `get_info(key)` | `GETINFO`: returns the value as text |
| `signal(name)` | `SIGNAL`: `NEWNYM`, `RELOAD`, `HUP`... |
| `set_conf(key, value)` | `SETCONF` for one option; `value` can be a list for repeated options |
| `set_options({...})` | `SETCONF` for several options in a single command: either all of them are applied or none |
| `reset_conf(*keys)` | `RESETCONF`: returns the options to their default value |
| `get_conf(key)` | `GETCONF`: list of values for an option; empty if it is at its default value |
| `get_circuits()` | List of `CircuitStatus` (`id`, `status`, `path`, `purpose`, `build_flags`, `created`) |
| `get_streams()` | List of `StreamStatus` (`id`, `status`, `circ_id`, `target`): which circuit carries each connection |
| `get_network_status(fingerprint)` | `RelayStatus` from the consensus (`fingerprint`, `nickname`, `address`, `or_port`) |
| `is_alive()` / `close()` | Connection state and shutdown |

```python
with open_controller(9051) as controller:
    controller.set_options({"ExitNodes": "{de},{nl}", "StrictNodes": "1"})
    for circuit in controller.get_circuits():
        print(circuit.id, circuit.status, circuit.purpose)
    controller.reset_conf("ExitNodes", "StrictNodes")
```

A connection handles one command at a time; it can be shared between threads (or between tasks,
for the async one). If an async command is cancelled before receiving its reply, the connection is
closed: open another one.

## Errors

They all derive from `ControllerError`:

- `ControlSocketError`: the connection could not be established, was dropped, timed out, or
  whatever is on the port doesn't speak the control protocol.
- `ControlAuthError`: Tor rejected the credentials or doesn't offer a usable method.
- `ControlReplyError`: Tor understood the command and rejected it; the reply code is available in
  `.code`.

See [Exceptions](../exceptions.md).

## Launching your own Tor

`launch_tor()` starts a `tor` process with the configuration you pass it and returns once it has
finished connecting to the network:

```python
from tor_session_manager import TorClient
from tor_session_manager.control import launch_tor

process = launch_tor(
    {
        "SocksPort": "9250",
        "ControlPort": "9251",
        "CookieAuthentication": "1",
        "DataDirectory": "/tmp/my-tor",
    },
    timeout=120,
)
try:
    with TorClient(socks_port=9250, control_port=9251) as client:
        print(client.get_ip())
finally:
    process.terminate()
    process.wait()
```

- An option's value can be a list, for options that are repeated.
- With `take_ownership=True` (the default), that Tor exits when your process exits.
- Use your own ports and `DataDirectory` so you don't clash with the system Tor.
- If Tor doesn't start, exits early or fails to connect within `timeout`, `TorLaunchError` is
  raised.

For a ready-made Tor with bridges there is `launch_bridged_tor()`; see [Bridges](./bridges.md).

## The stem backend

`TorClient(control_backend="stem")` uses [stem](https://stem.torproject.org/) instead of the
library's own client. It requires the `[stem]` extra, only exists in the sync client and is
deprecated: it emits a `DeprecationWarning` and will be removed in a future version.
