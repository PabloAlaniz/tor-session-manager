# Architecture

How the library is put together on the inside. It helps you get your bearings before reading the
code or sending a change; to use the library, the guides are enough.

## Two connections, two layers

The library talks to Tor over two independent paths, and the code is split the same way:

```
                         ┌───────────────────────────────┐
  your code ───────────▶ │  TorClient / TorClientAsync   │
                         └───────┬───────────────┬───────┘
                       requests  │               │  commands
                                 ▼               ▼
                         ┌──────────────┐ ┌──────────────┐
                         │  transport   │ │   control/   │
                         │ (httpx/curl) │ │  (protocol)  │
                         └──────┬───────┘ └──────┬───────┘
                                │ SOCKS5         │ control port
                                ▼                ▼
                         ┌───────────────────────────────┐
                         │              Tor              │
                         └───────────────────────────────┘
```

- **Data:** every HTTP client comes from `transport.py`. It is the only place that decides how a
  request is routed, which is why the [routing policy](./routing) can be guaranteed.
- **Control:** the `control/` package speaks the control port protocol: authenticating, requesting
  a new identity, reading and changing configuration, listing circuits.

## Modules

| Module | Responsibility |
|---|---|
| `client.py` | `TorClient`, the sync client: brings the two layers together and exposes the API |
| `aio.py` | `TorClientAsync`, the same on top of asyncio |
| `_base.py` | Configuration and I/O-free logic shared by the two clients |
| `transport.py` | Factory of HTTP clients routed through Tor (`httpx`, or `curl_cffi` with `impersonate`) |
| `control/_protocol.py` | I/O-free control protocol: reply parsing and command building |
| `control/_sync.py`, `control/_async.py` | Connection to the control port, blocking and asyncio |
| `control/_process.py` | `launch_tor`: launching a Tor process of its own and waiting for bootstrap |
| `circuits.py` | `CircuitInfo` and `RelayInfo` built from what Tor reports |
| `exits.py` | Validation and building of the `ExitNodes` value |
| `quality.py` | Latency and throughput measurement, `CircuitHealth` |
| `pool.py` | `CircuitPool`: several isolated circuits and picking the best one |
| `blocking.py` | `detect_block`: heuristic for recognizing a blocked response |
| `fingerprint.py`, `pacing.py` | Browser header profiles and per-host pacing |
| `ip_checkers.py` | Public IP lookup with several fallback services |
| `bridges.py` | Bridge lines and pluggable transports; launches Tor with that configuration |
| `diagnostics.py`, `cli.py` | Checks for the `status` command and the `tor-session` CLI |
| `pytest_plugin.py` | The `tor_client` fixture |
| `exceptions.py` | The [exception](./exceptions) hierarchy |

## Design decisions

### The control protocol does no I/O

Each operation in `control/_protocol.py` is a generator: it yields the command line that has to be
sent and receives the already parsed reply. It doesn't open sockets or wait for anything.

```python
def signal(name):
    command = f"SIGNAL {name}"
    expect_ok((yield command), command)
```

`Controller` (blocking sockets) and `AsyncController` (asyncio) only move bytes and feed the
same generator. That way the protocol logic exists only once, and the two controllers can't
behave differently. It also makes the protocol testable without a network, by feeding it
hand-built replies.

### The two clients share everything that doesn't wait

The same goes for the clients: `TorClient` and `TorClientAsync` inherit from `ClientBase`, home to
everything that is a decision and doesn't wait: how long until Tor accepts another `NEWNYM`, which
exit options to send, which circuit is the active one, how to prepare a request. Each client adds
only the `sleep` and the I/O that belong to it.

### Rotating is more than sending `NEWNYM`

`NEWNYM` makes Tor use new circuits for **new** connections. A connection that the HTTP client
keeps open stays on the previous circuit, and the cookies would link the new identity to the old
one. That's why `rotate()` does four things, in order:

1. waits, if needed, until 10 seconds have passed since the previous `NEWNYM` (Tor defers the ones
   that arrive earlier);
2. sends `NEWNYM`;
3. closes the HTTP session and opens a new one, with no connections or cookies;
4. waits `rotate_delay` so that a circuit is ready.

In the async client, requests that were in flight finish on the session they started on, and
that session is closed when the last one finishes.

### A pool lane is a pair of SOCKS credentials

Tor uses different circuits for SOCKS connections with different usernames and passwords
(`IsolateSOCKSAuth`, on by default). Each `CircuitPool` lane is an HTTP client with its own random
credentials against the same SOCKS port. There's no need to attach streams to circuits through the
control port.

### Heavy dependencies are optional

The base install depends only on `httpx` with SOCKS support. `curl_cffi` (the `[impersonate]`
extra) and `stem` (the `[stem]` extra, deprecated) are imported only when they are requested.

## How it's tested

| Level | What it uses | When it runs |
|---|---|---|
| Unit | Pure functions and the protocol with hand-built replies; property tests with Hypothesis for the parsers | On every PR |
| Fuzzing | Arbitrary input against the control protocol and bridge line parsers (`fuzz/`) | When a PR touches the parsers and once a week |
| With fake servers | A fake control port and a fake SOCKS proxy on `localhost` (`tests/conftest.py`), to test end to end without Tor | On every PR |
| Real Tor, no network | The `tor` binary with networking disabled: authentication and commands against a real Tor | On every PR |
| Real Tor, with network | Rotation, circuits, pool and async against the Tor network | Once a week |

The last two levels live in `tests/integration` and are enabled with `TSM_TOR_INTEGRATION=1` and
`TSM_TOR_NETWORK=1`.
