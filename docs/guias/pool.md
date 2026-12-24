# Pool de circuitos

Para elegir el circuito más rápido, `CircuitPool` mantiene varios circuitos en paralelo, los
benchmarkea y te deja usar el mejor:

```python
with TorClient() as client:
    with client.circuit_pool(size=4) as pool:
        pool.build().benchmark()  # levanta 4 circuitos y los mide
        best = pool.pin_fastest()
        print(f"Mejor circuito: {best.exit_ip} · {best.health.latency_ms:.0f} ms")

        # Usar el circuito más rápido para tus requests
        best.session.get(url)  # o httpx.Client(proxy=pool.pinned_proxy_url)

        # Ver el ranking, o descartar/pinear otro
        for c in pool.ranked():
            print(c.name, c.exit_ip, c.health.latency_ms)
        pool.prune(keep=2)  # quedarse solo con los 2 mejores
```

Cada "lane" del pool es un circuito **independiente**: se logra dándole a cada `httpx.Client`
una credencial SOCKS distinta, y Tor (con `IsolateSOCKSAuth`, activo por defecto) rutea cada
credencial por un circuito separado. `PooledCircuit` expone `session`, `proxy_url`, `proxies`, `health`
(`CircuitHealth`) y `exit_ip`. `drop(circuit)` recicla un lane (nueva credencial = circuito nuevo),
útil para descartar uno lento o bloqueado. Las credenciales llevan una parte aleatoria, así que los
lanes tampoco comparten circuito con otro pool u otro proceso que use el mismo Tor.

## Medición en paralelo y uso desde varios hilos

`benchmark()` mide todos los carriles a la vez, un hilo por carril: como son circuitos
independientes, el pool entero tarda más o menos lo que tarda el carril más lento.

El pool se puede compartir entre hilos: armar, descartar, podar y fijar carriles está protegido por
un lock.
