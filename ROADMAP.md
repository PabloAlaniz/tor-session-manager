# Roadmap — tor-session-manager

*Actualizado: 2026-12-26*

Único documento de planificación del proyecto: qué está hecho y qué ideas quedan por evaluar.
El detalle de cada versión publicada está en [`CHANGELOG.md`](CHANGELOG.md).

## Foco

Dos ejes que se cruzan en casi todas las funciones:

1. **Saltar bloqueos** 🛡️
   - *Llegar a Tor bajo censura:* bridges y pluggable transports.
   - *Esquivar bloqueos del destino:* exits en listas negras, challenges, selección de país de salida.
2. **Mejor calidad de conexión** ⚡
   - Medir y elegir circuitos rápidos, reintentos, concurrencia.

Todo dentro de los usos legítimos descritos en el README y en `CONTRIBUTING.md`.

## Hecho

### Funcionalidad (v1.0 → v2.0)

| Área | Qué hay | Módulo |
|------|---------|--------|
| ⚡🛡️ Robustez | IP checkers con fallback, `wait_for_new_ip()`, rotación que descarta conexiones y cookies | `ip_checkers.py`, `client.py` |
| ⚡ Introspección | `get_circuit_info()`, `get_exit_country()`, `list_circuits()` | `circuits.py` |
| ⚡ Medición | `measure_latency()`, `measure_throughput()`, `benchmark()`, `CircuitHealth` | `quality.py` |
| 🛡️ Selección de exit | `new_circuit()`, `set_exit_country()`, `pinned_exit()` | `exits.py` |
| ⚡ Pool de circuitos | `CircuitPool`: lanes aislados, ranking, `pin_fastest()`, `prune()` | `pool.py` |
| 🛡️ Bloqueo del destino | `detect_block()`, `request_with_retry()` con auto-rotación, `is_exit_blocklisted()` | `blocking.py` |
| ⚡ Async | `TorClientAsync` con la misma API que el cliente sync, `gather_requests()`, control asyncio sin hilos | `aio.py` |
| 🛡️ Censura | Bridge lines, obfs4 / snowflake / meek / webtunnel, `launch_bridged_tor()` | `bridges.py` |
| 🛡️ Anti-fingerprint | Perfiles de headers coherentes y rotación; pacing por host con backoff; fingerprint TLS de navegador (`impersonate`) | `fingerprint.py`, `pacing.py` |
| Producto | CLI `tor-session`, salida JSON, fixture de pytest, `py.typed` | `cli.py`, `pytest_plugin.py` |
| 🔌 Stack | HTTP con `httpx` (sync y async), controlador propio del puerto de control; Tor en otro host o por socket Unix | `transport.py`, `control/` |

En PyPI están publicadas la 1.0.0, la 1.10.0, la 1.11.0 y la 2.0.0; las versiones intermedias fueron hitos internos.

### Proyecto e infraestructura (v2.0)

- Python 3.11 a 3.15 (se quitaron 3.9 y 3.10), layout `src/`, uv + `uv.lock`, hatchling.
- ruff (formato y lint) y mypy estricto en la CI; coverage mínimo de 95 % con ramas (hoy 98 %).
- La CI corre en Linux, macOS y Windows, sin extras y con las versiones mínimas declaradas.
- Releases automáticas con release-please y publicación en PyPI por trusted publishing.
- Renovate con el preset compartido; CodeQL, OpenSSF Scorecard y dependency review.
- Ruleset en `main`: solo PRs con squash, con `ci-ok` y título en Conventional Commits.
- Estándares de comunidad: `CONTRIBUTING`, `SECURITY`, `CODE_OF_CONDUCT`, templates y `CODEOWNERS`.

## Ideas

Sin fechas ni compromiso: es la lista de lo que vale la pena evaluar, ordenada por cuánto destraba.

### 1. Confiabilidad de lo que ya existe

- **Hecho: test contra Tor real en la CI.** `tests/integration` corre contra el binario `tor`: el
  puerto de control (sin red) en cada PR, y la red real (IP, rotación, circuitos, pool, async,
  impersonate) en un workflow semanal, `tor-network.yml`.
- **Hecho: `mypy --strict`** en todo el paquete, y docstrings en toda la API pública.
- **Métricas de rotación.** Tiempo y tasa de éxito por rotación, expuestos igual que `CircuitHealth`.
- **Hecho: `examples/` y un Docker Compose con Tor preconfigurado**, para probar sin tocar el `torrc` propio.
- **Hecho: sitio de documentación.** El README pasó los 25 KB; se repartió en un sitio VitePress, como el resto
  de los repos omni.

### 2. El controlador: dejar de depender solo de stem

- **Hecho: controlador propio.** `tor_session_manager.control` habla el protocolo de control con la
  stdlib, en sync y asyncio, y lanza Tor para bridges. stem queda como backend opcional
  (`control_backend="stem"`), ya deprecado. Falta: retirarlo cuando el propio tenga uso real.
- **Descartado: [aiostem](https://pypi.org/project/aiostem/).** Solo async y arrastra `pydantic` y
  `cryptography`, más pesado que el problema.
- **Seguir a [Arti](https://blog.torproject.org/arti_2_6_0_released/).** El cliente en Rust del Tor
  Project va por la serie 2.x y su interfaz RPC sigue en desarrollo; todavía no reemplaza al
  control port de C Tor. Cuando madure, sería un segundo backend.

### 3. Saltar bloqueos 🛡️

- **Hecho: fingerprint TLS (JA3) opcional** con [curl_cffi](https://github.com/lexiforest/curl_cffi),
  extra `[impersonate]`. Se verificó que resuelve DNS por el proxy y que ignora `NO_PROXY`.
- **Chequeo de exit contra la lista pública de exits de Tor**, además del sondeo actual de
  `is_exit_blocklisted()`, para distinguir "bloqueado por ser exit de Tor" de otros bloqueos.
- **Obtener bridges automáticamente** en vez de pegar bridge lines a mano.
- **Middleware para Scrapy.** Scrapy no habla SOCKS nativo; hay que evaluar el camino.

### 4. Calidad de conexión ⚡

- **Conflux.** Tor reparte tráfico entre varios circuitos que comparten exit (`ConfluxEnabled`, en
  `auto` por defecto). Ideas: exponer si está activo, y medir cómo afecta a `benchmark()` y al
  aislamiento del pool. No hay guía oficial de tuning para clientes, así que primero hay que medir.
- **Varias instancias de Tor gestionadas.** `launch_bridged_tor()` ya levanta un Tor propio;
  generalizarlo daría paralelismo real más allá de los lanes por credencial SOCKS.
- **Eventos del controlador.** Suscribirse a `CIRC` / `STREAM` en lugar de consultar, para reaccionar
  cuando un circuito muere.

### 5. Servicios onion

- Requests a direcciones `.onion` documentadas y testeadas, y servicios onion efímeros para tests.
  Antes estaba fuera de alcance; se reabre como idea porque no depende de exits.

### 6. Difusión

- Artículo sobre scraping ético con Tor; sumar el proyecto a listas *awesome* de Python y scraping.

## Fuera de alcance

- GUI o app de escritorio, soporte móvil.
- Cadenas de proxies (Tor → otro proxy).
- Resolver CAPTCHAs o saltear autenticación: la librería detecta el bloqueo y rota, nada más.

## Decisiones

- **Tor del sistema, no embebido.** La librería controla un Tor ya instalado (o uno que lanza para
  bridges) en vez de traer su propia implementación: es más liviana y deja el control al usuario.
- **Controlador propio en lugar de stem.** stem fue la librería oficial, pero ya casi no se
  mantiene. El puerto de control se maneja con un cliente propio, sin dependencias; stem queda
  como backend opcional y deprecado.
- **`socks5h` siempre.** La `h` hace que el DNS se resuelva dentro de Tor; sin ella, las consultas
  DNS exponen la IP real.
- **SemVer y Conventional Commits.** `feat` sube la minor, `fix` la patch, y los cambios
  incompatibles suben la major; la versión la calcula release-please.
