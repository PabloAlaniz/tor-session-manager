# Usar el puerto de control directamente

`TorClient` cubre lo habitual. Para todo lo demás que ofrece el puerto de control,
`tor_session_manager.control` expone el cliente que la librería usa por dentro: sin dependencias,
con una versión bloqueante y otra para asyncio.

## Conectarse

`open_controller()` conecta al puerto de `127.0.0.1` y autentica (con `address=` va a otro host, y
con `socket_path=` a un socket Unix de control):

```python
from tor_session_manager.control import open_controller

with open_controller(9051) as controller:
    print(controller.get_info("version"))
    controller.signal("NEWNYM")
```

Con password: `open_controller(9051, password="...")`. En asyncio:

```python
import asyncio
from tor_session_manager.control import open_async_controller


async def main():
    async with await open_async_controller(9051) as controller:
        print(await controller.get_info("status/bootstrap-phase"))


asyncio.run(main())
```

Para otra dirección, o para separar la conexión de la autenticación, están las clases:

```python
from tor_session_manager.control import Controller

controller = Controller.from_port(address="127.0.0.1", port=9051, timeout=10)
controller.authenticate()  # o authenticate("password")
...
controller.close()
```

`timeout` acota la conexión y la espera de cada respuesta.

## Operaciones

`Controller` y `AsyncController` tienen los mismos métodos; en el segundo son corrutinas.

| Método | Qué hace |
|---|---|
| `get_info(key)` | `GETINFO`: devuelve el valor como texto |
| `signal(name)` | `SIGNAL`: `NEWNYM`, `RELOAD`, `HUP`... |
| `set_conf(key, value)` | `SETCONF` de una opción; `value` puede ser una lista para opciones repetidas |
| `set_options({...})` | `SETCONF` de varias opciones en un solo comando: se aplican todas o ninguna |
| `reset_conf(*keys)` | `RESETCONF`: vuelve las opciones a su valor por defecto |
| `get_conf(key)` | `GETCONF`: lista de valores de una opción; vacía si está en su valor por defecto |
| `get_circuits()` | Lista de `CircuitStatus` (`id`, `status`, `path`, `purpose`, `build_flags`, `created`) |
| `get_streams()` | Lista de `StreamStatus` (`id`, `status`, `circ_id`, `target`): qué circuito lleva cada conexión |
| `get_network_status(fingerprint)` | `RelayStatus` del consenso (`fingerprint`, `nickname`, `address`, `or_port`) |
| `is_alive()` / `close()` | Estado y cierre de la conexión |

```python
with open_controller(9051) as controller:
    controller.set_options({"ExitNodes": "{de},{nl}", "StrictNodes": "1"})
    for circuit in controller.get_circuits():
        print(circuit.id, circuit.status, circuit.purpose)
    controller.reset_conf("ExitNodes", "StrictNodes")
```

Una conexión atiende un comando a la vez; se puede compartir entre hilos (o entre tareas, la
async). Si un comando async se cancela antes de recibir su respuesta, la conexión se cierra: abrí
otra.

## Errores

Todos derivan de `ControllerError`:

- `ControlSocketError`: no se pudo conectar, se cortó, expiró el timeout, o lo que hay en el
  puerto no habla el protocolo de control.
- `ControlAuthError`: Tor rechazó las credenciales o no ofrece un método utilizable.
- `ControlReplyError`: Tor entendió el comando y lo rechazó; el código de la respuesta queda en
  `.code`.

Ver [Excepciones](../excepciones.md).

## Lanzar un Tor propio

`launch_tor()` arranca un proceso `tor` con la configuración que le pases y vuelve cuando terminó
de conectarse a la red:

```python
from tor_session_manager import TorClient
from tor_session_manager.control import launch_tor

process = launch_tor(
    {
        "SocksPort": "9250",
        "ControlPort": "9251",
        "CookieAuthentication": "1",
        "DataDirectory": "/tmp/mi-tor",
    },
    timeout=120,
)
try:
    with TorClient(socks_port=9250, control_port=9251) as client:
        print(client.get_ip())
finally:
    process.terminate()
    process.wait()
```

- El valor de una opción puede ser una lista, para opciones que se repiten.
- Con `take_ownership=True` (el valor por defecto), ese Tor termina cuando termina tu proceso.
- Usá puertos y `DataDirectory` propios para no chocar con el Tor del sistema.
- Si Tor no arranca, sale antes de tiempo o no llega a conectarse dentro de `timeout`, se lanza
  `TorLaunchError`.

Para un Tor con bridges ya armado está `launch_bridged_tor()`; ver [Bridges](./bridges.md).

## El backend stem

`TorClient(control_backend="stem")` usa [stem](https://stem.torproject.org/) en lugar del cliente
propio. Necesita el extra `[stem]`, solo existe en el cliente sync y está deprecado: emite
`DeprecationWarning` y se va a quitar en una versión futura.
