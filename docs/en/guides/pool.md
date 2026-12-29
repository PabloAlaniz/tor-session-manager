# Circuit pool

To pick the fastest circuit, `CircuitPool` keeps several circuits in parallel, benchmarks them and
lets you use the best one:

```python
with TorClient() as client:
    with client.circuit_pool(size=4) as pool:
        pool.build().benchmark()  # brings up 4 circuits and measures them
        best = pool.pin_fastest()
        print(f"Best circuit: {best.exit_ip} · {best.health.latency_ms:.0f} ms")

        # Use the fastest circuit for your requests
        best.session.get(url)  # or httpx.Client(proxy=pool.pinned_proxy_url)

        # See the ranking, or drop/pin another one
        for c in pool.ranked():
            print(c.name, c.exit_ip, c.health.latency_ms)
        pool.prune(keep=2)  # keep only the 2 best
```

Each "lane" in the pool is an **independent** circuit: this is achieved by giving each
`httpx.Client` a different SOCKS credential, and Tor (with `IsolateSOCKSAuth`, enabled by default)
routes each credential through a separate circuit. `PooledCircuit` exposes `session`, `proxy_url`,
`proxies`, `health` (`CircuitHealth`) and `exit_ip`. `drop(circuit)` recycles a lane (new
credential = new circuit), which is useful for discarding a slow or blocked one. The credentials
include a random part, so lanes don't share a circuit with another pool or another process using
the same Tor either.

## Parallel measurement and use from multiple threads

`benchmark()` measures all lanes at once, one thread per lane: since they are independent
circuits, the whole pool takes roughly as long as the slowest lane.

The pool can be shared between threads: building, dropping, pruning and pinning lanes is protected
by a lock.
