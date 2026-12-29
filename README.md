# 🧅 Tor Session Manager

Una librería Python liviana para gestionar sesiones Tor y rotar circuitos programáticamente.

[![CI](https://github.com/PabloAlaniz/tor-session-manager/actions/workflows/ci.yml/badge.svg)](https://github.com/PabloAlaniz/tor-session-manager/actions/workflows/ci.yml)
[![PyPI version](https://img.shields.io/pypi/v/tor-session-manager.svg)](https://pypi.org/project/tor-session-manager/)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![OpenSSF Best Practices](https://www.bestpractices.dev/projects/19015/badge)](https://www.bestpractices.dev/projects/19015)

**Español** · [English](README.en.md)

📖 **Documentación:** <https://pabloalaniz.github.io/tor-session-manager/>

> ⚠️ **Uso legítimo.** Pensada para scraping ético, investigación de seguridad, testing de privacidad
> e investigación académica. Respetá siempre `robots.txt`, los términos de servicio y los rate
> limits. El autor no se responsabiliza por el mal uso.

## Instalación

```bash
pip install tor-session-manager
```

Requiere Python 3.11+ y un Tor corriendo localmente con el puerto de control habilitado. En el
`torrc`:

```
ControlPort 9051
CookieAuthentication 1
```

Los pasos por sistema operativo, los puertos personalizados y la autenticación por password están
en [Configurar Tor](https://pabloalaniz.github.io/tor-session-manager/configurar-tor).

Extras opcionales: `tor-session-manager[impersonate]` (fingerprint TLS de un navegador real) y
`tor-session-manager[stem]` (el backend de control anterior, deprecado).

> 🔄 **¿Venís de la 1.x?** Mirá
> [Migrar de 1.x a 2.0](https://pabloalaniz.github.io/tor-session-manager/migracion-2.0).

## Uso

```python
from tor_session_manager import TorClient

with TorClient() as client:
    print(f"IP actual: {client.get_ip()}")

    client.rotate()  # identidad nueva: otro circuito, sin cookies ni conexiones previas
    print(f"IP nueva: {client.get_ip()}")

    response = client.request("https://check.torproject.org/api/ip")
    print(response.json())
```

Asíncrono, para requests concurrentes:

```python
import asyncio
from tor_session_manager import TorClientAsync


async def main():
    async with TorClientAsync(max_concurrency=5) as client:
        responses = await client.gather_requests(["https://example.com"] * 10)
        print([r.status_code for r in responses if r is not None])


asyncio.run(main())
```

Desde la terminal:

```bash
tor-session status   # diagnóstico: controlador, autenticación, bootstrap, proxy
tor-session ip       # IP de salida actual
tor-session rotate   # rota y muestra la IP nueva
```

## Qué trae

| | |
|---|---|
| [Rotación verificada](https://pabloalaniz.github.io/tor-session-manager/guias/cliente) | `rotate()`, `wait_for_new_ip()`, IP checkers con fallback |
| [Circuitos y calidad](https://pabloalaniz.github.io/tor-session-manager/guias/circuitos-y-calidad) | Inspección de circuitos, país del exit, latencia y throughput |
| [Nodo de salida](https://pabloalaniz.github.io/tor-session-manager/guias/nodo-de-salida) | Exit por país o por relay, `pinned_exit()` |
| [Pool de circuitos](https://pabloalaniz.github.io/tor-session-manager/guias/pool) | Circuitos aislados en paralelo y selección del más rápido |
| [Bloqueos](https://pabloalaniz.github.io/tor-session-manager/guias/bloqueos) | Detección de challenges y reintento por otro exit |
| [Async](https://pabloalaniz.github.io/tor-session-manager/guias/async) | `TorClientAsync` sobre httpx, control de Tor en asyncio |
| [Bridges](https://pabloalaniz.github.io/tor-session-manager/guias/bridges) | obfs4, snowflake, meek y webtunnel con un Tor lanzado por la librería |
| [Headers, pacing y TLS](https://pabloalaniz.github.io/tor-session-manager/guias/fingerprint) | Perfiles de headers, pacing por host, `impersonate` |
| [CLI](https://pabloalaniz.github.io/tor-session-manager/cli) y [fixture de pytest](https://pabloalaniz.github.io/tor-session-manager/pytest) | `tor-session` con salida JSON; `tor_client` para tests |

## Qué garantiza y qué no

Todo el tráfico de la librería sale por el puerto SOCKS de Tor con `socks5h`: el DNS se resuelve
dentro de Tor, no hay fallback a conexión directa y las variables de entorno de proxy no cambian
la ruta. Eso no equivale a anonimato: no protege de exits maliciosos, de la correlación de tráfico
ni de lo que tu propio código revele. El detalle está en
[Qué garantiza y qué no](https://pabloalaniz.github.io/tor-session-manager/modelo-de-amenazas).

## Más

- [Troubleshooting](https://pabloalaniz.github.io/tor-session-manager/troubleshooting) y
  [excepciones](https://pabloalaniz.github.io/tor-session-manager/excepciones)
- [Ejemplos listos para correr](https://github.com/PabloAlaniz/tor-session-manager/tree/main/examples), con un Tor en Docker para probar sin tocar
  tu `torrc`
- [Referencia de la API](https://pabloalaniz.github.io/tor-session-manager/api/) y [arquitectura](https://pabloalaniz.github.io/tor-session-manager/arquitectura)
- [Changelog](https://github.com/PabloAlaniz/tor-session-manager/blob/main/CHANGELOG.md) y
  [roadmap](https://github.com/PabloAlaniz/tor-session-manager/blob/main/ROADMAP.md)

## Contribuciones

¡Las contribuciones son bienvenidas! Antes de abrir un issue o pull request, leé la
[guía de contribución](https://github.com/PabloAlaniz/tor-session-manager/blob/main/CONTRIBUTING.md).

- Participar implica aceptar el
  [Código de Conducta](https://github.com/PabloAlaniz/tor-session-manager/blob/main/CODE_OF_CONDUCT.md).
- Las vulnerabilidades se reportan en privado según la
  [Política de Seguridad](https://github.com/PabloAlaniz/tor-session-manager/blob/main/SECURITY.md),
  no como issue público.

## Licencia

MIT License - ver [LICENSE](https://github.com/PabloAlaniz/tor-session-manager/blob/main/LICENSE).

## Autor

**Pablo Alaniz** - [@PabloAlaniz](https://github.com/PabloAlaniz)
