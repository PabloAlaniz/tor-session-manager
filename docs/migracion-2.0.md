# Migrar de 1.x a 2.0

La 2.0 cambia el stack HTTP de `requests` + `aiohttp` a `httpx`, reemplaza `stem` por un cliente
propio del puerto de control y requiere Python 3.11+.

::: warning La 1.x está deprecada
No recibe más versiones ni correcciones de seguridad. Todo lo nuevo sale en la 2.x.
:::

## Resumen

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

## Respuestas: de `requests` a `httpx`

`request()` devuelve un `httpx.Response`. Lo más usado no cambia (`status_code`, `headers`, `text`,
`content`, `json()`, `raise_for_status()`), pero hay diferencias que rompen código existente:

| `requests` | `httpx` |
|---|---|
| `response.ok` | `response.is_success` |
| `response.url` es un `str` | Es un `httpx.URL`; usá `str(response.url)` |
| `response.iter_content()` | `response.iter_bytes()` |
| `request(..., stream=True)` | No está en `request()`; para descargas grandes usá tu propio cliente `httpx` con `client.proxy_url` |
| `request(..., data=b"...")` con bytes | `request(..., content=b"...")` |

`request()` rechaza, además de `proxies`, las opciones `proxy`, `mounts` y `transport`.

En el pool, `PooledCircuit.session` pasó de `requests.Session` a `httpx.Client`.

## Rotación

`rotate()` ahora descarta las conexiones abiertas y las cookies de la sesión, para que la identidad
nueva no quede vinculada a la anterior. Si tu código rotaba manteniendo un login, después de rotar
hay que volver a autenticarse.

También respeta el intervalo de Tor: entre dos rotaciones del mismo cliente pasan al menos 10
segundos, porque Tor no atiende `NEWNYM` más seguido.

## Tipos de datos

`CircuitInfo`, `RelayInfo` y `CircuitHealth` usan `slots`: ya no aceptan atributos que no estén
declarados.

## Si el controlador nuevo te da problemas

El backend anterior sigue disponible en el cliente sync mientras dure la transición:

```bash
pip install "tor-session-manager[stem]"
```

```python
client = TorClient(control_backend="stem")
```

Está deprecado. Si lo necesitás por un problema del cliente propio,
[abrí un issue](https://github.com/PabloAlaniz/tor-session-manager/issues) con el detalle.
