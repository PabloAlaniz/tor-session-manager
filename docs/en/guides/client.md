# The client: `TorClient`

```python
TorClient(
    control_port: int = 9051,    # Tor control port
    socks_port: int = 9050,      # Tor SOCKS proxy port  
    password: str = None,        # Control port password (if you don't use cookie auth)
    rotate_delay: float = 2.0,   # Seconds to wait after rotating
    rotate_headers: bool = False,  # Rotate browser header profiles in request()
    rate_limit: float = None,    # Minimum seconds between requests to the same host
    control_backend: str = "native",  # "native" or "stem" (requires the [stem] extra)
    verify = True,               # TLS verification: True, path to a CA bundle or ssl.SSLContext
    impersonate: str = None,     # "chrome", "firefox", "safari"... ([impersonate] extra)
    control_host: str = "127.0.0.1",  # Control port host
    socks_host: str = "127.0.0.1",    # SOCKS port host
    control_socket: str = None,  # Unix control socket; replaces control_host and control_port
)
```

> 🎛️ **Built-in controller:** the control port is handled by the library's own client, with no
> dependencies (NULL, password and `SAFECOOKIE` authentication; `GETINFO`, `SIGNAL`,
> `SETCONF`/`RESETCONF`). `control_backend="stem"` keeps the previous stem-based implementation,
> in the sync client only; it is deprecated (it emits a `DeprecationWarning`) and will be removed
> in a future version. To use the built-in controller directly, even from asyncio, there is
> `tor_session_manager.control` (`Controller`, `AsyncController`, `launch_tor`).

**Methods:**

| Method | Description |
|--------|-------------|
| `is_ready()` | Check whether Tor is running and bootstrapped |
| `rotate()` | Request a new circuit (new exit IP) |
| `get_ip()` | Get the current public IP through Tor (with fallback across several services) |
| `wait_for_new_ip(previous_ip=None, max_attempts=5)` | Rotate until the exit IP actually changes |
| `list_circuits()` | List all active Tor circuits (`CircuitInfo`) |
| `get_circuit_info(circuit_id=None)` | Details of one circuit, or of the active circuit (the one carrying the most recent stream) |
| `get_exit_country(circuit_id=None)` | ISO country code of the circuit's exit node |
| `measure_latency(url=None, samples=3)` | Latency (ms, median of N samples) of the current circuit |
| `measure_throughput(url=None)` | Download bandwidth (KB/s) of the current circuit |
| `benchmark(...)` | Combines latency + throughput into a `CircuitHealth` |
| `set_exit_country(country, strict=True)` | Force the exit node's country |
| `set_exit_nodes(countries=None, fingerprints=None, strict=True)` | Restrict exits by country and/or fingerprint |
| `reset_exit_nodes()` | Clear any exit restriction |
| `new_circuit(exit_country=None, exit_fingerprint=None, ...)` | Build a new circuit with the chosen exit |
| `pinned_exit(...)` | Context manager: pins the exit and, on leaving, restores the restriction that was there before |
| `circuit_pool(size=3)` | Create a `CircuitPool` of isolated circuits bound to this client |
| `request(url, method="GET", ...)` | Make a request through Tor; returns an `httpx.Response` |
| `request_with_retry(url, max_rotations=3, ...)` | Request that rotates to a new exit if it detects a block |
| `close()` | Close the HTTP session opened by `with`; leaving the block already does it |
| `is_exit_blocklisted(url)` | Reason the current exit is blocked when requesting `url` (or `None`) |
| `proxy_url` | `socks5h://` URL of the SOCKS port, for `httpx.Client(proxy=...)` |
| `proxies` | The same URL as a `{"http": ..., "https": ...}` dict, for `requests` |

> 💡 **Verified rotation:** `rotate()` sometimes reuses the same exit node, so the IP may not
> change. `wait_for_new_ip()` rotates repeatedly until it observes a different IP (or runs out of
> `max_attempts`), which is useful when you need to guarantee a new exit between requests.

```python
with TorClient() as client:
    old_ip = client.get_ip()
    new_ip = client.wait_for_new_ip(previous_ip=old_ip)
    print(f"{old_ip} -> {new_ip}")
```

> 🔁 **IP checkers with fallback:** `get_ip()` tries several services in order
> (ipify, ifconfig.me, icanhazip, httpbin), so a single one going down doesn't break IP
> resolution. If all of them fail it raises `AllIPCheckersFailedError`.

**Context Managers:**

```python
# Standard usage - checks that Tor is ready
with TorClient() as client:
    ...

# Rotate before a specific operation
with client.rotated_session():
    # Fresh circuit for this block
    ...
```
