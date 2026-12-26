# El cliente: `TorClient`

```python
TorClient(
    control_port: int = 9051,    # Puerto de control de Tor
    socks_port: int = 9050,      # Puerto proxy SOCKS de Tor  
    password: str = None,        # Password del puerto de control (si no usás cookie auth)
    rotate_delay: float = 2.0,   # Segundos de espera después de rotar
    rotate_headers: bool = False,  # Rotar perfiles de headers de navegador en request()
    rate_limit: float = None,    # Segundos mínimos entre requests al mismo host
    control_backend: str = "native",  # "native" o "stem" (requiere el extra [stem])
    verify = True,               # Verificación TLS: True, ruta a un CA bundle o ssl.SSLContext
    impersonate: str = None,     # "chrome", "firefox", "safari"... (extra [impersonate])
    control_host: str = "127.0.0.1",  # Host del puerto de control
    socks_host: str = "127.0.0.1",    # Host del puerto SOCKS
    control_socket: str = None,  # Socket Unix de control; reemplaza a control_host y control_port
)
```

> 🎛️ **Controlador propio:** el puerto de control se maneja con un cliente propio, sin
> dependencias (autenticación NULL, password y `SAFECOOKIE`; `GETINFO`, `SIGNAL`,
> `SETCONF`/`RESETCONF`). `control_backend="stem"` mantiene la implementación anterior basada en
> stem, solo en el cliente sync; está deprecado (emite `DeprecationWarning`) y se va a quitar en
> una versión futura. Para usar el controlador propio directo, incluso desde asyncio, está
> `tor_session_manager.control` (`Controller`, `AsyncController`, `launch_tor`).

**Métodos:**

| Método | Descripción |
|--------|-------------|
| `is_ready()` | Verificar si Tor está corriendo y bootstrapped |
| `rotate()` | Solicitar nuevo circuito (nueva IP de salida) |
| `get_ip()` | Obtener IP pública actual a través de Tor (con fallback entre varios servicios) |
| `wait_for_new_ip(previous_ip=None, max_attempts=5)` | Rotar hasta que la IP de salida realmente cambie |
| `list_circuits()` | Listar todos los circuitos Tor activos (`CircuitInfo`) |
| `get_circuit_info(circuit_id=None)` | Detalle de un circuito, o del circuito activo (el que lleva el stream más reciente) |
| `get_exit_country(circuit_id=None)` | Código de país ISO del nodo de salida del circuito |
| `measure_latency(url=None, samples=3)` | Latencia (ms, mediana de N muestras) del circuito actual |
| `measure_throughput(url=None)` | Ancho de banda de descarga (KB/s) del circuito actual |
| `benchmark(...)` | Combina latencia + throughput en un `CircuitHealth` |
| `set_exit_country(country, strict=True)` | Forzar el país del nodo de salida |
| `set_exit_nodes(countries=None, fingerprints=None, strict=True)` | Restringir exits por país y/o fingerprint |
| `reset_exit_nodes()` | Limpiar cualquier restricción de exit |
| `new_circuit(exit_country=None, exit_fingerprint=None, ...)` | Construir circuito nuevo con el exit elegido |
| `pinned_exit(...)` | Context manager: fija el exit y al salir repone la restricción que había antes |
| `circuit_pool(size=3)` | Crear un `CircuitPool` de circuitos aislados ligado a este cliente |
| `request(url, method="GET", ...)` | Hacer un request a través de Tor; devuelve un `httpx.Response` |
| `request_with_retry(url, max_rotations=3, ...)` | Request que rota a un exit nuevo si detecta bloqueo |
| `close()` | Cerrar la sesión HTTP abierta por `with`; salir del bloque ya lo hace |
| `is_exit_blocklisted(url)` | Motivo de bloqueo del exit actual al pedir `url` (o `None`) |
| `proxy_url` | URL `socks5h://` del puerto SOCKS, para `httpx.Client(proxy=...)` |
| `proxies` | La misma URL como dict `{"http": ..., "https": ...}`, para `requests` |

> 💡 **Rotación verificada:** `rotate()` a veces reutiliza el mismo nodo de salida, así que la IP puede
> no cambiar. `wait_for_new_ip()` rota repetidamente hasta observar una IP distinta (o agotar
> `max_attempts`), útil cuando necesitás garantizar un exit nuevo entre requests.

```python
with TorClient() as client:
    ip_vieja = client.get_ip()
    ip_nueva = client.wait_for_new_ip(previous_ip=ip_vieja)
    print(f"{ip_vieja} -> {ip_nueva}")
```

> 🔁 **IP checkers con fallback:** `get_ip()` prueba varios servicios en orden
> (ipify, ifconfig.me, icanhazip, httpbin), de modo que la caída de uno solo no rompe la resolución
> de IP. Si todos fallan levanta `AllIPCheckersFailedError`.

**Context Managers:**

```python
# Uso estándar - verifica que Tor esté listo
with TorClient() as client:
    ...

# Rotar antes de una operación específica
with client.rotated_session():
    # Circuito fresco para este bloque
    ...
```
