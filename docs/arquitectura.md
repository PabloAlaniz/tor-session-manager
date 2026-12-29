# Arquitectura

Cómo está armada la librería por dentro. Sirve para ubicarse antes de leer el código o de mandar un
cambio; para usarla alcanza con las guías.

## Dos conexiones, dos capas

La librería habla con Tor por dos caminos independientes, y el código está separado igual:

```
                         ┌───────────────────────────────┐
  tu código ───────────▶ │  TorClient / TorClientAsync   │
                         └───────┬───────────────┬───────┘
                       requests  │               │  comandos
                                 ▼               ▼
                         ┌──────────────┐ ┌──────────────┐
                         │  transport   │ │   control/   │
                         │ (httpx/curl) │ │ (protocolo)  │
                         └──────┬───────┘ └──────┬───────┘
                                │ SOCKS5         │ puerto de control
                                ▼                ▼
                         ┌───────────────────────────────┐
                         │              Tor              │
                         └───────────────────────────────┘
```

- **Datos:** todo cliente HTTP sale de `transport.py`. Es el único lugar que decide cómo se rutea
  un request, y por eso la [política de enrutamiento](./enrutamiento) se puede garantizar.
- **Control:** el paquete `control/` habla el protocolo del puerto de control: autenticar, pedir
  una identidad nueva, leer y cambiar configuración, listar circuitos.

## Módulos

| Módulo | Responsabilidad |
|---|---|
| `client.py` | `TorClient`, el cliente sync: junta las dos capas y expone la API |
| `aio.py` | `TorClientAsync`, lo mismo sobre asyncio |
| `_base.py` | Configuración y lógica sin E/S que comparten los dos clientes |
| `transport.py` | Fábrica de clientes HTTP ruteados por Tor (`httpx`, o `curl_cffi` con `impersonate`) |
| `control/_protocol.py` | Protocolo de control sin E/S: parseo de respuestas y armado de comandos |
| `control/_sync.py`, `control/_async.py` | Conexión al puerto de control, bloqueante y asyncio |
| `control/_process.py` | `launch_tor`: lanzar un proceso Tor propio y esperar el bootstrap |
| `circuits.py` | `CircuitInfo` y `RelayInfo` a partir de lo que informa Tor |
| `exits.py` | Validación y armado del valor de `ExitNodes` |
| `quality.py` | Medición de latencia y throughput, `CircuitHealth` |
| `pool.py` | `CircuitPool`: varios circuitos aislados y elección del mejor |
| `blocking.py` | `detect_block`: heurística para reconocer una respuesta bloqueada |
| `fingerprint.py`, `pacing.py` | Perfiles de headers de navegador y ritmo por host |
| `ip_checkers.py` | Consulta de la IP pública con varios servicios de respaldo |
| `bridges.py` | Bridge lines y pluggable transports; lanza Tor con esa configuración |
| `diagnostics.py`, `cli.py` | Chequeos del comando `status` y la CLI `tor-session` |
| `pytest_plugin.py` | La fixture `tor_client` |
| `exceptions.py` | La jerarquía de [excepciones](./excepciones) |

## Decisiones de diseño

### El protocolo de control no hace E/S

Cada operación de `control/_protocol.py` es un generador: entrega la línea de comando que hay que
mandar y recibe la respuesta ya parseada. No abre sockets ni espera nada.

```python
def signal(name):
    command = f"SIGNAL {name}"
    expect_ok((yield command), command)
```

`Controller` (sockets bloqueantes) y `AsyncController` (asyncio) solo mueven bytes y alimentan al
mismo generador. Así la lógica del protocolo existe una sola vez, y los dos controladores no pueden
comportarse distinto. También hace que el protocolo se pueda probar sin red, pasándole respuestas
armadas a mano.

### Los dos clientes comparten todo lo que no espera

Con los clientes pasa lo mismo: `TorClient` y `TorClientAsync` heredan de `ClientBase`, donde vive
todo lo que es decisión y no espera: cuánto falta para que Tor acepte otro `NEWNYM`, qué opciones de
exit mandar, cuál es el circuito activo, cómo preparar un request. Cada cliente agrega solo el
`sleep` y la E/S que le tocan.

### Rotar es más que mandar `NEWNYM`

`NEWNYM` hace que Tor use circuitos nuevos para las conexiones **nuevas**. Una conexión que el
cliente HTTP mantiene abierta sigue en el circuito anterior, y las cookies vincularían la identidad
nueva con la vieja. Por eso `rotate()` hace cuatro cosas, en orden:

1. espera, si hace falta, a que pasen 10 segundos desde el `NEWNYM` anterior (Tor posterga los que
   llegan antes);
2. manda `NEWNYM`;
3. cierra la sesión HTTP y abre una nueva, sin conexiones ni cookies;
4. espera `rotate_delay` para que haya un circuito listo.

En el cliente async, los requests que estaban en curso terminan en la sesión en la que empezaron, y
esa sesión se cierra cuando termina el último.

### Un carril del pool es un par de credenciales SOCKS

Tor usa circuitos distintos para conexiones SOCKS con usuario y password distintos
(`IsolateSOCKSAuth`, activo por defecto). Cada carril de `CircuitPool` es un cliente HTTP con
credenciales propias y aleatorias contra el mismo puerto SOCKS. No hace falta asignar streams a
circuitos por el puerto de control.

### Las dependencias pesadas son opcionales

La instalación base depende solo de `httpx` con soporte SOCKS. `curl_cffi` (extra `[impersonate]`)
y `stem` (extra `[stem]`, deprecado) se importan recién cuando se piden.

## Cómo se prueba

| Nivel | Qué usa | Cuándo corre |
|---|---|---|
| Unitario | Funciones puras y el protocolo con respuestas armadas a mano; tests de propiedades con Hypothesis para los parsers | En cada PR |
| Fuzzing | Entradas arbitrarias contra los parsers del protocolo de control y de líneas de bridge (`fuzz/`) | Cuando un PR toca los parsers y una vez por semana |
| Con servidores falsos | Un puerto de control y un proxy SOCKS falsos en `localhost` (`tests/conftest.py`), para probar de punta a punta sin Tor | En cada PR |
| Tor real, sin red | El binario `tor` con la red deshabilitada: autenticación y comandos contra un Tor de verdad | En cada PR |
| Tor real, con red | Rotación, circuitos, pool y async contra la red Tor | Una vez por semana |

Los dos últimos niveles están en `tests/integration` y se activan con `TSM_TOR_INTEGRATION=1` y
`TSM_TOR_NETWORK=1`.
