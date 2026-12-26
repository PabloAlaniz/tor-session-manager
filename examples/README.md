# Ejemplos

Scripts cortos que se pueden correr tal cual. Necesitan la librería instalada
(`pip install tor-session-manager`) y un Tor con el puerto de control habilitado.

| Script | Qué muestra |
|---|---|
| [`rotate_ip.py`](rotate_ip.py) | Ver la IP de salida, rotar hasta que cambie y listar los saltos del circuito |
| [`pinned_exit.py`](pinned_exit.py) | Salir por un país elegido durante un bloque de requests |
| [`retry_when_blocked.py`](retry_when_blocked.py) | Rotar de exit cuando el sitio bloquea, con headers rotados y ritmo por host |
| [`circuit_pool.py`](circuit_pool.py) | Mantener varios circuitos a la vez y usar el más rápido |
| [`async_scrape.py`](async_scrape.py) | Bajar muchas URLs en paralelo con el cliente async |

```bash
python examples/rotate_ip.py
```

## Sin tocar tu `torrc`: Tor en Docker

[`docker/`](docker/) trae un Tor ya configurado, con el puerto de control protegido por password y
los dos puertos publicados solo en `127.0.0.1`:

```bash
cd examples/docker
export TOR_CONTROL_PASSWORD='elegí-uno'
docker compose up --build tor
```

Con eso corriendo, los scripts de arriba funcionan desde tu máquina: leen el password de
`TOR_CONTROL_PASSWORD`.

```bash
TOR_CONTROL_PASSWORD='elegí-uno' python examples/rotate_ip.py
```

`docker compose up --build` (sin `tor`) levanta además un segundo contenedor que usa ese Tor por la
red interna de Compose, con `control_host` y `socks_host`
([`docker/compose_demo.py`](docker/compose_demo.py)).

Si tu Tor usa autenticación por cookie, no definas `TOR_CONTROL_PASSWORD`.
