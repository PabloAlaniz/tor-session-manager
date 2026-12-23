# Migrar de 1.x a 2.0

La 2.0 cambia el stack HTTP de `requests` + `aiohttp` a `httpx`, y requiere Python 3.11+.

| Antes (1.x) | Ahora (2.0) |
|---|---|
| `request()` devolvía `requests.Response` | Devuelve `httpx.Response`: mismos `status_code`, `headers`, `text`, `content`, `json()` y `raise_for_status()` |
| `TorClientAsync.request()` devolvía `AsyncResponse` (dataclass propia) | Devuelve `httpx.Response`; `AsyncResponse` es ahora un alias de `httpx.Response` |
| `request(..., allow_redirects=False)` | `request(..., follow_redirects=False)` (los redirects se siguen por defecto, como antes) |
| `request(..., verify="/ca.pem")` por request | `TorClient(verify="/ca.pem")` al crear el cliente |
| `pip install tor-session-manager[async]` | El async viene incluido; el extra `[async]` sigue existiendo pero vacío |
| `stem` se instalaba siempre | El backend por defecto es el propio; `stem` solo con el extra `[stem]` |
| Errores `requests.*` / `aiohttp.*` | Errores `httpx.*` (`httpx.TransportError`, `httpx.HTTPStatusError`...) |
| Un password incorrecto hacía que `is_ready()` devolviera `False` | `is_ready()` y `with TorClient()` lanzan `ControlAuthError` |
| Un comando rechazado por Tor salía como `TorConnectionError` o como excepción de `stem` | Sale como `ControlReplyError`, que no es `TorConnectionError` (ver [Excepciones](./excepciones.md)) |
| `launch_bridged_tor()` lanzaba `OSError` | Lanza `TorLaunchError`, que también es `OSError` |
| `control_backend="stem"` | Sigue funcionando con el extra `[stem]`, pero está deprecado |
| Fingerprints de exit de cualquier largo | `set_exit_nodes(fingerprints=...)` exige 40 dígitos hexadecimales |
| Transports desconocidos se buscaban en el `PATH` | Hay que pasar su binario en `transport_paths` |
| `CircuitPool.pinned_proxies` para `requests` | Sigue igual; además `pinned_proxy_url` y `PooledCircuit.proxy_url` para `httpx` |
| Python 3.10 | Python 3.11+ |

`client.proxies` y `pool.pinned_proxies` siguen devolviendo el dict de siempre, así que el código
que usa `requests` por su cuenta con esos proxies no cambia (necesita `requests[socks]` instalado).
