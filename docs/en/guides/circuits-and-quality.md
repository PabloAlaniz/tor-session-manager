# Circuits and connection quality

## Inspecting circuits

You can see which relays make up your circuits and which country you exit through:

```python
with TorClient() as client:
    info = client.get_circuit_info()  # active circuit
    print(f"Circuit {info.id} · status {info.status}")
    for hop in info.path:
        print(f"  {hop.nickname or hop.fingerprint} ({hop.country or '??'})")

    exit_relay = info.exit_relay
    print(f"Exit: {exit_relay.address} in {info.exit_country}")

    # You can also list all circuits or query just the exit country
    print(f"Active circuits: {len(client.list_circuits())}")
    print(f"Exit country: {client.get_exit_country()}")
```

**Which circuit is the active one.** Tor has no single "current" circuit: it picks one per
connection. `get_circuit_info()` with no arguments returns the circuit carrying the most recently
opened stream according to Tor. A request you just made inside the `with` keeps its connection open
for a few seconds, so that is the circuit it went out through. If there is no open stream, it
returns an approximation: the most recently created `BUILT` circuit with purpose `GENERAL`.

Streams from other programs using the same Tor count too, and with a
[pool](./pool) each lane goes through its own circuit.

`CircuitInfo` exposes `id`, `status`, `purpose`, `path` (a list of `RelayInfo`), `build_flags`,
`created`, and the `exit_relay` and `exit_country` properties. `RelayInfo` has `fingerprint`,
`nickname`, `address` and `country`. Resolving the exit's IP/country is best-effort: if GeoIP or
the consensus lookup fails, those fields are left as `None` without breaking the call.

## Measuring circuit quality

You can measure how good the current circuit is (latency and bandwidth, at the application level
through Tor) to decide whether it is worth rotating:

```python
with TorClient() as client:
    health = client.benchmark()
    print(f"Latency: {health.latency_ms:.0f} ms")
    print(f"Throughput: {health.throughput_kbps:.0f} KB/s")

    # Or measure them separately
    print(f"Latency: {client.measure_latency(samples=5):.0f} ms")

    # Rotate if the circuit is slow
    if health.latency_ms and health.latency_ms > 2000:
        client.rotate()
```

`benchmark()` is best-effort: if one metric fails (e.g. the throughput endpoint goes down), that
field is left as `None` and the other one is still reported. `CircuitHealth` exposes `latency_ms`,
`throughput_kbps`, `samples`, `measured_at` (epoch) and the `ok` property (True if at least one
metric was resolved).
