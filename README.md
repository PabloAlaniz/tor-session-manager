# 🧅 Tor Session Manager

Una librería Python liviana para gestionar sesiones Tor y rotar circuitos programáticamente.

[![CI](https://github.com/PabloAlaniz/tor-session-manager/actions/workflows/ci.yml/badge.svg)](https://github.com/PabloAlaniz/tor-session-manager/actions/workflows/ci.yml)
[![PyPI version](https://img.shields.io/pypi/v/tor-session-manager.svg)](https://pypi.org/project/tor-session-manager/)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

## 🎯 Casos de Uso

Esta librería está diseñada para propósitos **legítimos**:

- **Web Scraping Ético**: Rotar IPs para respetar rate limits mientras recolectás datos que tenés autorización para acceder
- **Investigación de Seguridad**: Testear cómo tus aplicaciones manejan requests desde diferentes ubicaciones geográficas
- **Testing de Privacidad**: QA para aplicaciones enfocadas en privacidad y sistemas de detección de VPN/proxy
- **Investigación Académica**: Estudiar comportamiento de redes, patrones de censura o características de la red Tor
- **Penetration Testing**: Evaluaciones de seguridad autorizadas que requieren rotación de IP

> ⚠️ **Aviso de Responsabilidad**: Siempre respetá `robots.txt`, términos de servicio y rate limits. Esta herramienta es solo para uso legítimo. El autor no se responsabiliza por mal uso.

## 📦 Instalación

```bash
pip install tor-session-manager
```

Requiere Python 3.11+. La única dependencia es [`httpx`](https://www.python-httpx.org/) (con
`socksio` para SOCKS); el cliente async viene incluido. Extras opcionales:

- `tor-session-manager[impersonate]`: imitar el fingerprint TLS/HTTP2 de un navegador real con
  [`curl_cffi`](https://github.com/lexiforest/curl_cffi), `TorClient(impersonate="chrome")`.
- `tor-session-manager[stem]`: el backend de control anterior, `TorClient(control_backend="stem")`.

> 🔄 **¿Venís de la 1.x?** Mirá [Migrar a 2.0](#-migrar-a-20).

### Prerequisitos

Necesitás Tor corriendo localmente con el puerto de control habilitado:

**macOS (Homebrew):**
```bash
brew install tor
# Editá /opt/homebrew/etc/tor/torrc y agregá:
#   ControlPort 9051
#   CookieAuthentication 1
brew services start tor
```

**Linux (Ubuntu/Debian):**
```bash
sudo apt install tor
# Editá /etc/tor/torrc y descomentá/agregá:
#   ControlPort 9051
#   CookieAuthentication 1
sudo systemctl restart tor
```

**Windows:**
Descargá desde [torproject.org](https://www.torproject.org/download/) y configurá `torrc`.

## 🚀 Inicio Rápido

### Uso Básico

```python
from tor_session_manager import TorClient

with TorClient() as client:
    print(f"IP actual: {client.get_ip()}")
    
    client.rotate()  # Obtener nuevo circuito
    
    print(f"Nueva IP: {client.get_ip()}")
```

### One-liner

```python
from tor_session_manager import rotate_and_get_ip

nueva_ip = rotate_and_get_ip()
print(f"Nueva IP: {nueva_ip}")
```

### Requests a través de Tor

```python
from tor_session_manager import TorClient

with TorClient() as client:
    response = client.request("https://httpbin.org/ip")  # un httpx.Response
    print(response.json())
```

Para usar tu propio cliente HTTP, `client.proxy_url` es la URL `socks5h://` del puerto SOCKS
(DNS resuelto por Tor) y `client.proxies` el mismo valor con la forma que espera `requests`:

```python
import httpx

with httpx.Client(proxy=client.proxy_url, trust_env=False) as http:
    http.get("https://httpbin.org/ip")

# requests sigue funcionando si lo tenés instalado con SOCKS: pip install "requests[socks]"
requests.get("https://httpbin.org/ip", proxies=client.proxies, timeout=30)
```

### Scraping con Rotación

```python
import time
from tor_session_manager import TorClient


def scrape_con_rotacion(urls: list[str], delay: float = 1.0):
    """Scrapear URLs con rotación automática de IP y rate limiting."""
    resultados = []

    with TorClient() as client:
        for i, url in enumerate(urls):
            # Rotar cada 10 requests
            if i > 0 and i % 10 == 0:
                client.rotate()
                print(f"Rotado a nueva IP: {client.get_ip()}")

            # Delay respetuoso entre requests
            time.sleep(delay)

            response = client.request(url, timeout=30)
            resultados.append(response.text)

    return resultados
```

## 📖 Referencia de API

### TorClient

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
| `get_circuit_info(circuit_id=None)` | Detalle de un circuito, o del circuito activo (BUILT/GENERAL más reciente) |
| `get_exit_country(circuit_id=None)` | Código de país ISO del nodo de salida del circuito |
| `measure_latency(url=None, samples=3)` | Latencia (ms, mediana de N muestras) del circuito actual |
| `measure_throughput(url=None)` | Ancho de banda de descarga (KB/s) del circuito actual |
| `benchmark(...)` | Combina latencia + throughput en un `CircuitHealth` |
| `set_exit_country(country, strict=True)` | Forzar el país del nodo de salida |
| `set_exit_nodes(countries=None, fingerprints=None, strict=True)` | Restringir exits por país y/o fingerprint |
| `reset_exit_nodes()` | Limpiar cualquier restricción de exit |
| `new_circuit(exit_country=None, exit_fingerprint=None, ...)` | Construir circuito nuevo con el exit elegido |
| `pinned_exit(...)` | Context manager: fija el exit y lo limpia al salir |
| `circuit_pool(size=3)` | Crear un `CircuitPool` de circuitos aislados ligado a este cliente |
| `request(url, method="GET", ...)` | Hacer un request a través de Tor; devuelve un `httpx.Response` |
| `request_with_retry(url, max_rotations=3, ...)` | Request que rota a un exit nuevo si detecta bloqueo |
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

### Inspección de circuitos

Podés ver qué relays componen tus circuitos y por qué país salís:

```python
with TorClient() as client:
    info = client.get_circuit_info()  # circuito activo (BUILT/GENERAL más reciente)
    print(f"Circuito {info.id} · estado {info.status}")
    for hop in info.path:
        print(f"  {hop.nickname or hop.fingerprint} ({hop.country or '??'})")

    exit_relay = info.exit_relay
    print(f"Salida: {exit_relay.address} en {info.exit_country}")

    # También podés listar todos los circuitos o consultar solo el país de salida
    print(f"Circuitos activos: {len(client.list_circuits())}")
    print(f"País de salida: {client.get_exit_country()}")
```

`CircuitInfo` expone `id`, `status`, `purpose`, `path` (lista de `RelayInfo`), `build_flags`,
`created`, y las propiedades `exit_relay` y `exit_country`. `RelayInfo` tiene `fingerprint`,
`nickname`, `address` y `country`. La resolución de IP/país del exit es best-effort: si el GeoIP
o la consulta al consenso fallan, esos campos quedan en `None` sin romper la llamada.

### Medición de calidad del circuito

Podés medir qué tan bueno es el circuito actual (latencia y ancho de banda, a nivel aplicación a
través de Tor) para decidir si conviene rotar:

```python
with TorClient() as client:
    health = client.benchmark()
    print(f"Latencia: {health.latency_ms:.0f} ms")
    print(f"Throughput: {health.throughput_kbps:.0f} KB/s")

    # O medir por separado
    print(f"Latencia: {client.measure_latency(samples=5):.0f} ms")

    # Rotar si el circuito está lento
    if health.latency_ms and health.latency_ms > 2000:
        client.rotate()
```

`benchmark()` es best-effort: si una métrica falla (p. ej. cae el endpoint de throughput), ese campo
queda en `None` y la otra se reporta igual. `CircuitHealth` expone `latency_ms`, `throughput_kbps`,
`samples`, `measured_at` (epoch) y la propiedad `ok` (True si al menos una métrica se resolvió).

### Elegir el nodo de salida (país / a demanda)

Podés forzar por qué país —o por qué relay— salís, útil para esquivar bloqueos del destino que
prohíben ciertas IPs de salida:

```python
with TorClient() as client:
    # Salir por un país específico y confirmar que el circuito funciona
    nueva_ip = client.new_circuit(exit_country="de")
    print(f"Saliendo por Alemania: {nueva_ip} ({client.get_exit_country()})")

    # Pinear el exit solo para un bloque; se limpia automáticamente al salir
    with client.pinned_exit(countries=["nl"]):
        client.request(url)  # sale por Países Bajos

    # Limpiar cualquier restricción manualmente
    client.reset_exit_nodes()
```

> ⚠️ **StrictNodes y países sin exits:** con `strict=True` (por defecto) Tor usa *solo* exits que
> cumplan la restricción. Si el país no tiene exits usables, no puede armar circuito;
> `new_circuit(verify=True)` (default) lo detecta y levanta `TorSessionError` con un mensaje claro en
> vez de colgarse. La restricción persiste a nivel del proceso Tor hasta que la limpiás con
> `reset_exit_nodes()` (o usás `pinned_exit`, que lo hace por vos).

### Pool de circuitos y "best circuit"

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

### Detección de bloqueo del destino y auto-rotación

Muchos sitios bloquean IPs de salida Tor (Cloudflare, CAPTCHA, 403/429). `request_with_retry()`
detecta esas respuestas y rota a un exit nuevo automáticamente hasta pasar:

```python
with TorClient() as client:
    # Rota de exit hasta obtener una respuesta no bloqueada (o levanta BlockedResponseError)
    response = client.request_with_retry(
        "https://sitio-que-bloquea-tor.com", max_rotations=5
    )
    print(response.status_code)

    # ¿El exit actual está bloqueado por este sitio?
    motivo = client.is_exit_blocklisted("https://sitio-que-bloquea-tor.com")
    if motivo:
        print(f"Exit bloqueado: {motivo}")
```

La detección (`detect_block`) reconoce challenges de Cloudflare/CAPTCHA en el body y statuses de
bloqueo (403/429/503). Es **heurística** —un 403 legítimo puede parecer un bloqueo—, así que los
marcadores y statuses son ajustables:

```python
response = client.request_with_retry(
    url,
    markers=("acceso denegado", "captcha"),  # marcadores de challenge propios
    statuses={403, 429, 503, 418},  # statuses considerados bloqueo
)
```

Cuando se agotan las rotaciones sin éxito, levanta `BlockedResponseError` (con `.reason` y
`.response` para inspeccionar el último intento).

### Async / scraping concurrente

Para scraping paralelo hay un cliente async, `TorClientAsync`, incluido en la instalación base:

```python
import asyncio
from tor_session_manager import TorClientAsync


async def main():
    async with TorClientAsync(max_concurrency=10) as client:
        print(await client.get_ip())

        # Descargar muchas URLs concurrentemente (acotado por max_concurrency)
        urls = ["https://httpbin.org/get"] * 50
        responses = await client.gather_requests(urls)
        ok = [r for r in responses if r is not None]
        print(f"{len(ok)}/{len(urls)} OK")

        # También async: rotate(), request_with_retry(), benchmark(),
        # set_exit_country(), new_circuit()
        await client.rotate()


asyncio.run(main())
```

Los requests van por un `httpx.AsyncClient` ruteado por Tor y devuelven `httpx.Response`, igual que
el cliente sync. El control (rotate, selección de exit) usa el cliente de control asyncio propio,
sin hilos. Cada URL que falla en `gather_requests` queda como `None` en su posición, sin cortar el
lote.

`TorClientAsync` cubre el núcleo del cliente sync, no toda su API: la introspección de circuitos,
el pool, `rotate_headers`, `rate_limit` y `wait_for_new_ip()` existen solo en `TorClient`. Además
hay que usarlo siempre con `async with`.

### Bridges y pluggable transports (bajo censura)

Cuando el ISP o el país bloquean Tor *mismo*, los relays normales son inalcanzables. Con **bridges**
(relays no listados) y **pluggable transports** (obfs4, snowflake, meek, webtunnel) el tráfico se
ofusca para no parecer Tor. La librería lanza un Tor gestionado con esa config:

```python
from tor_session_manager import launch_bridged_tor, TorClient

# Las bridge lines las obtenés de https://bridges.torproject.org o Telegram @GetBridgesBot
proc = launch_bridged_tor(
    bridges=[
        "obfs4 192.0.2.1:443 0123...CDEF cert=... iat-mode=0",
        "obfs4 192.0.2.2:443 89AB...4567 cert=... iat-mode=0",
    ],
    socks_port=9050,
    control_port=9051,
)

# Ahora usás el TorClient normal contra esos puertos
with TorClient(control_port=9051, socks_port=9050) as client:
    print(client.get_ip())

proc.terminate()  # cerrar el Tor gestionado al terminar
```

> ⚠️ **Binarios de los transports:** `obfs4proxy`, `snowflake-client`, etc. **no** vienen con la
> librería — tienen que estar instalados y en el `PATH` (o pasás la ruta con
> `transport_paths={"obfs4": "/ruta/obfs4proxy"}`). Si falta el binario, se levanta `BridgeConfigError`
> con un mensaje claro. Para un transport que la librería no conoce hay que pasar su ruta en
> `transport_paths`: el nombre que viene en una bridge line nunca elige qué binario ejecuta Tor.

`UseBridges`/`Bridge`/`ClientTransportPlugin` son opciones de *arranque* de Tor (no se pueden encender
en un Tor ya corriendo), por eso el flujo soportado es lanzar un Tor propio. También podés usar
`parse_bridge_line()` y `build_bridge_config()` por separado si querés armar tu propio `torrc`.

### Anti-fingerprint: rotación de headers + pacing

Rotar la IP no alcanza si cada request lleva el mismo `User-Agent`: ese fingerprint te identifica igual.
`TorClient` puede rotar perfiles de headers coherentes (de navegadores reales) y pacear el ritmo por
host con backoff adaptativo ante 429:

```python
client = TorClient(
    rotate_headers=True, rate_limit=1.0
)  # 1s mínimo entre requests por host

with client:
    # request() inyecta un perfil de headers distinto por request y respeta el ritmo
    r1 = client.request("https://ejemplo.com/a")
    r2 = client.request(
        "https://ejemplo.com/b"
    )  # espera ~1s; si el host devuelve 429, el ritmo se ensancha
```

También podés usar los componentes sueltos: `HeaderRotator` (round-robin sobre `BROWSER_PROFILES`,
o `shuffle=True`) y `RateLimiter` (pacing por host con `acquire()`/`record()`).

### Imitar el fingerprint TLS de un navegador

`httpx` usa el `ssl` de la stdlib, así que el fingerprint **JA3/TLS y HTTP/2 del handshake es fijo**
y delata que no sos un navegador, aunque rotes headers. Con el extra `[impersonate]` el transporte
pasa a [`curl_cffi`](https://github.com/lexiforest/curl_cffi), que reproduce el handshake de un
navegador real:

```bash
pip install "tor-session-manager[impersonate]"
```

```python
with TorClient(impersonate="chrome") as client:
    client.request("https://ejemplo.com")  # handshake y headers de Chrome, por Tor

async with TorClientAsync(impersonate="safari") as client:
    await client.request("https://ejemplo.com")
```

- La política de enrutamiento es la misma: `socks5h` (el nombre lo resuelve Tor), sin variables de
  entorno, y además libcurl tiene fijado `NOPROXY` vacío para que su propia lectura de `NO_PROXY`
  no pueda saltear el proxy. Los tests lo comprueban contra el proxy SOCKS5 falso, también con
  `NO_PROXY=*`.
- Las lanes de `CircuitPool` también imitan al navegador y conservan su aislamiento.
- No se combina con `rotate_headers=True` (el navegador imitado ya manda sus headers):
  levanta `ValueError`.
- Las respuestas y errores son los de `curl_cffi` (`curl_cffi.requests.Response`), con los mismos
  `status_code`, `headers`, `text`, `content`, `json()` y `raise_for_status()`. `request()`
  acepta `follow_redirects` y `content` como en httpx; el resto de los kwargs va a curl_cffi.
- `verify` acepta `True`/`False` o la ruta a un CA bundle (no un `ssl.SSLContext`).

## 🔒 Política de enrutamiento

Todos los clientes HTTP de la biblioteca (`TorClient`, `TorClientAsync` y las lanes de
`CircuitPool`) salen de `tor_session_manager.transport` y usan `socks5h://127.0.0.1:<puerto>`
con `trust_env=False`:

- El nombre del destino viaja al proxy y lo resuelve Tor; nunca el resolver local.
- `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, `NO_PROXY` (y sus variantes en minúscula), `.netrc`,
  `SSL_CERT_FILE` y `SSL_CERT_DIR` no cambian la ruta ni lo que se envía, tampoco en redirecciones,
  que sigue el mismo cliente.
- Si el SOCKS no está disponible, la solicitud falla; no se reintenta por una conexión directa.
  Los checkers alternativos de IP conservan la misma ruta.

`request(...)` y `request_with_retry(...)`, en ambos clientes, rechazan con `ValueError` los
argumentos `proxies`, `proxy`, `mounts` y `transport`, incluso con `None`. Elegí el puerto mediante
`socks_port` al crear el cliente. Para una CA personalizada pasá `verify="/ruta/ca.pem"` (o un
`ssl.SSLContext`) al crear el cliente; no desactives la verificación TLS.

Los tests de esta política corren contra un proxy SOCKS5 falso que registra cada túnel, y
comprueban que el destino viaja como nombre (no como IP resuelta localmente), también en
redirecciones y en async.

Esta política cubre los clientes administrados por la biblioteca. `client.proxy_url` y
`client.proxies` no endurecen un cliente externo: si armás el tuyo, pasale `trust_env=False`
y no le agregues overrides por solicitud. El proxy configurado
debe ser un Tor confiable: este enrutamiento no garantiza anonimato ni demuestra por
sí solo que el servidor SOCKS pertenece a Tor.

## 🖥️ CLI

Instalar el paquete deja disponible el comando `tor-session`:

```bash
tor-session ip                 # IP de salida actual
tor-session rotate             # rota y muestra la nueva IP
tor-session circuit            # relays del circuito activo y país de salida
tor-session country            # país del nodo de salida
tor-session benchmark          # latencia + throughput del circuito
tor-session status --json      # snapshot completo en JSON (para monitoreo)
```

Flags comunes: `--control-port`, `--socks-port`, `--password`, `--password-file` y `--json` (salida
machine-readable).
Se aceptan antes o después del subcomando: `tor-session --json status` y
`tor-session status --json` son equivalentes. Los puertos deben estar entre 1 y 65535.
Preferí autenticación por cookie. Si usás password, un valor pasado con `--password` puede ser
visible en el historial del shell o la lista de procesos: usá `--password-file RUTA` (se lee la
primera línea) o la variable de entorno `TOR_CONTROL_PASSWORD`.

`status` conserva los campos `version`, `ready`, `ip`, `exit_country`, `num_circuits` y
`health`, y agrega `checks` y `errors`. Cada check usa `ok`, `failed` o `not_checked`:

- `controller`: conexión al puerto de control.
- `authentication`: autenticación en el puerto de control; falla de credenciales distinguida de conexión.
- `bootstrap`: progreso informado por Tor; debe alcanzar 100%.
- `socks`: el listener local responde al saludo SOCKS5 sin autenticación.
- `connectivity`: un checker público devuelve una IP válida a través del SOCKS configurado.

`ready` requiere los cinco checks exitosos. Si falla SOCKS o el bootstrap está incompleto,
la conectividad pública queda sin comprobar. La ruta SOCKS se diagnostica incluso si
el controlador no está disponible. El saludo SOCKS y una IP pública válida no certifican
que ese proxy sea Tor ni garantizan anonimato.

Exit codes: `0` si está listo, `1` si `ready=false` (o el comando falla), `2` para
argumentos inválidos. Los errores de campos auxiliares se informan en `errors` y no
cambian por sí solos la disponibilidad. En modo `--json`, los errores de ejecución se
emiten como JSON; los errores de sintaxis de argumentos siguen el formato de argparse.
Las sondas locales de diagnóstico usan un timeout de 3 segundos por operación; no es
un límite global de `status`: los checkers y benchmarks conservan sus timeouts habituales.
`status` hace consultas externas para conectividad y métricas a través del proxy.

Ejemplo de observabilidad (con `pipefail` para conservar el error de `status`):

```bash
set -o pipefail
tor-session status --json | jq '{ready, checks, ip, errors}'
```

## 🧪 Fixture de pytest

El paquete registra una fixture `tor_client` (vía entry point de pytest) que provee un `TorClient`
listo, o **skipea** el test si Tor no está corriendo:

```python
def test_mi_scraper(tor_client):
    assert tor_client.get_ip()  # se saltea automáticamente si no hay Tor
```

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

### Excepciones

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

## ⚙️ Cómo Funciona

Esta librería actúa como un puente entre tu código Python y la red Tor:

```
Tu código  →  TorClient  →  Tor Proxy (SOCKS5)  →  Internet
                   ↕
            Controlador Tor
           (rotación de circuitos)
```

### Componentes

1. **Proxy SOCKS5** (puerto 9050): Tu tráfico HTTP/HTTPS pasa por acá para salir a través de Tor
2. **Puerto de Control** (puerto 9051): Permite enviar comandos a Tor (como rotar circuitos)
3. **TorClient**: Maneja la autenticación y envía señales al controlador, con el cliente de
   control propio de `tor_session_manager.control`

### Flujo de Rotación

1. Se envía señal `NEWNYM` al puerto de control de Tor
2. Tor usa circuitos nuevos, con otros nodos relay, para las conexiones nuevas
3. El cliente descarta su sesión HTTP y abre una nueva: las conexiones que seguían abiertas
   quedarían en el circuito anterior, y las cookies vincularían la identidad nueva con la vieja
4. Se espera `rotate_delay` segundos (por defecto 2s) para que el circuito se establezca
5. Las próximas requests usarán el nuevo circuito → nueva IP de salida

Si usás tu propio cliente HTTP con `client.proxy_url`, cerralo y creá uno nuevo después de rotar:
`NEWNYM` no afecta a las conexiones que ya están abiertas.

### Limitaciones

- **Rate limits de Tor**: Tor atiende como mucho un `NEWNYM` cada 10 segundos. Si llamás a `rotate()`
  antes, espera lo que falte para que la rotación tenga efecto
- **Velocidad**: Tor es más lento que una conexión directa (3+ saltos en la red)
- **Misma IP posible**: Ocasionalmente podés obtener la misma IP después de rotar (aunque es poco probable)

## 🔧 Configuración

### Puertos Personalizados

```python
client = TorClient(
    control_port=9151,  # Puerto de control no estándar
    socks_port=9150,  # Puerto SOCKS no estándar
)
```

### Autenticación por Password

Si usás password auth en lugar de cookie auth:

```python
client = TorClient(password="tu_password_de_control")
```

### Logging

Habilitá debug logging para ver qué está pasando:

```python
import logging

logging.basicConfig(level=logging.DEBUG)
```

## 🧪 Testeando tu Setup

```python
from tor_session_manager import TorClient

client = TorClient()

if client.is_ready():
    print("✅ Tor está corriendo y listo")
    with client:
        print(f"📍 Tu IP de Tor: {client.get_ip()}")
else:
    print("❌ Tor no está listo - verificá la instalación")
```

## 🔍 Troubleshooting

### "ControlSocketError: Cannot connect to Tor's control port" / "TorNotReadyError: Tor is not ready"

`rotate()` y el resto de las operaciones de control lanzan `ControlSocketError` (que es un
`TorConnectionError`) si no pueden conectarse; `with TorClient()` lanza `TorNotReadyError`.

**Causas comunes:**
- Tor no está corriendo → `brew services start tor` (macOS) o `sudo systemctl start tor` (Linux)
- Puerto de control no habilitado → agregá `ControlPort 9051` en `torrc`
- Firewall bloqueando conexión local

**Verificar:**
```bash
# Verificar si Tor está corriendo
ps aux | grep tor

# En Linux, verificar status
sudo systemctl status tor
```

### "ControlAuthError: Tor rejected authentication" / "Cannot read Tor's auth cookie"

Tor está corriendo pero no acepta las credenciales: el password no coincide con el
`HashedControlPassword` del `torrc`, o tu usuario no puede leer el archivo de cookie (en Debian y
Ubuntu hay que pertenecer al grupo `debian-tor`). Esperar no lo arregla, por eso se informa como
error de autenticación y no como "Tor no está listo".

### Tor recién iniciado

Tor puede tardar unos segundos en conectarse a la red. Esperá ~10-15 segundos después de iniciar Tor antes de usar la librería.

**Verificar status:**
```python
from tor_session_manager import TorClient

client = TorClient()
if client.is_ready():
    print("✅ Listo")
else:
    print("❌ Esperá un momento y volvé a intentar")
```

### "IPFetchError: Failed to fetch IP address"

**Causas:**
- Tor no está ruteando el tráfico correctamente
- Problema de conectividad general
- Sitio de verificación de IP bloqueado

**Solución:**
1. Verificá que Tor esté corriendo
2. Probá manualmente: `curl --proxy socks5h://127.0.0.1:9050 https://api.ipify.org`
3. Si falla, verificá la configuración de Tor

### Puertos personalizados no funcionan

Si cambiaste los puertos en `torrc`, asegurate de reiniciar Tor:

```bash
# macOS
brew services restart tor

# Linux
sudo systemctl restart tor
```

### La rotación no cambia la IP

Esto puede pasar ocasionalmente. Tor tiene un pool finito de nodos de salida y puede asignarte el mismo. Intentá rotar nuevamente o esperá unos segundos.

### Logging para debugging

Habilitá logs detallados para ver qué está pasando:

```python
import logging

logging.basicConfig(
    level=logging.DEBUG, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
```

## 🔄 Migrar a 2.0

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
| Un comando rechazado por Tor salía como `TorConnectionError` o como excepción de `stem` | Sale como `ControlReplyError`, que no es `TorConnectionError` (ver [Excepciones](#excepciones)) |
| `launch_bridged_tor()` lanzaba `OSError` | Lanza `TorLaunchError`, que también es `OSError` |
| `control_backend="stem"` | Sigue funcionando con el extra `[stem]`, pero está deprecado |
| Fingerprints de exit de cualquier largo | `set_exit_nodes(fingerprints=...)` exige 40 dígitos hexadecimales |
| Transports desconocidos se buscaban en el `PATH` | Hay que pasar su binario en `transport_paths` |
| `CircuitPool.pinned_proxies` para `requests` | Sigue igual; además `pinned_proxy_url` y `PooledCircuit.proxy_url` para `httpx` |
| Python 3.10 | Python 3.11+ |

`client.proxies` y `pool.pinned_proxies` siguen devolviendo el dict de siempre, así que el código
que usa `requests` por su cuenta con esos proxies no cambia (necesita `requests[socks]` instalado).

## 🤝 Contribuciones

¡Las contribuciones son bienvenidas! Antes de abrir un issue o pull request, leé la [guía de contribución](CONTRIBUTING.md).

- Participar implica aceptar el [Código de Conducta](CODE_OF_CONDUCT.md).
- Las vulnerabilidades se reportan en privado según la [Política de Seguridad](SECURITY.md), no como issue público.

## 📄 Licencia

MIT License - ver [LICENSE](LICENSE) para detalles.

## 👤 Autor

**Pablo Alaniz** - [@PabloAlaniz](https://github.com/PabloAlaniz)

---

*Construido para la comunidad de investigación de seguridad e ingeniería de datos* 🔐
