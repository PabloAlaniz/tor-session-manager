# Excepciones

| Excepción | Descripción |
|-----------|-------------|
| `TorSessionError` | Excepción base de todo lo que lanza la librería |
| `TorConnectionError` | No hay una conexión usable con el puerto de control |
| `TorNotReadyError` | Tor no está corriendo o no terminó de hacer bootstrap |
| `TorLaunchError` | Un Tor lanzado por la librería no arrancó o no llegó a hacer bootstrap (también es `OSError`) |
| `IPFetchError` | No se puede determinar la IP pública |
| `AllIPCheckersFailedError` | Fallaron todos los servicios de checkeo de IP (subclase de `IPFetchError`) |
| `BlockedResponseError` | La respuesta siguió bloqueada tras agotar las rotaciones de exit |
| `BridgeConfigError` | Bridge line inválida o binario de pluggable transport faltante |
| `ControllerError` | Base de los errores del puerto de control |
| `ControlSocketError` | Conexión caída, timeout, o el puerto no habla el protocolo de control (también es `TorConnectionError`) |
| `ControlAuthError` | Tor rechazó la autenticación, o no hay un método de autenticación usable (también es `TorConnectionError`) |
| `ControlReplyError` | Tor entendió el comando y lo rechazó; el código queda en `.code` |

`except TorConnectionError` cubre los problemas para llegar al puerto de control o autenticarse.
Un comando rechazado (`ControlReplyError`: una opción desconocida, un valor inválido) no es un
problema de conexión, así que no entra ahí; para cualquier error del puerto de control usá
`except ControllerError`.

Los errores de red de los requests son las excepciones de `httpx` (`httpx.TimeoutException`,
`httpx.ConnectError`, etc., todas bajo `httpx.HTTPError`), también con `impersonate`: las de
`curl_cffi` se convierten a su equivalente de `httpx` y la original queda en `__cause__`. Los
argumentos inválidos lanzan `ValueError`.
