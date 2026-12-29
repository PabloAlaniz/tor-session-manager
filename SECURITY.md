# Política de Seguridad

## Versiones soportadas

| Versión | Soporte |
|---|---|
| 2.x (última menor) | ✅ Recibe correcciones de seguridad |
| 2.x (menores anteriores) | ❌ Actualizá a la última |
| 1.x | ❌ Deprecada: no recibe correcciones de ningún tipo |

Las correcciones salen solo en la última versión menor publicada en [PyPI](https://pypi.org/project/tor-session-manager/). Si usás la 1.x, seguí la guía para [migrar a 2.0](https://pabloalaniz.github.io/tor-session-manager/migracion-2.0).

## Cómo reportar una vulnerabilidad

**No abras un issue público** para reportar vulnerabilidades.

Usá alguna de estas vías privadas:

1. **GitHub (preferida):** pestaña *Security* → [**Report a vulnerability**](https://github.com/PabloAlaniz/tor-session-manager/security/advisories/new).
2. **Email:** pablo@culturainteractiva.com con el asunto `[SECURITY] tor-session-manager`.

Incluí, en lo posible:

- Versión de la librería, de Python y de Tor, y sistema operativo.
- Descripción del problema y su impacto.
- Pasos para reproducirlo o una prueba de concepto mínima.
- Si tenés una propuesta de fix, bienvenida.

## Qué esperar

- **Acuse de recibo:** dentro de los 5 días hábiles.
- **Evaluación inicial:** dentro de los 14 días, con confirmación (o no) del problema y un plan.
- **Corrección:** según la severidad. Se publica una versión nueva en PyPI y un advisory en GitHub, con crédito a quien lo reportó si así lo desea.

Pedimos no divulgar públicamente el problema hasta que haya una versión corregida disponible.

## Alcance

Qué garantiza la librería y qué no está descrito en [Qué garantiza y qué no](https://pabloalaniz.github.io/tor-session-manager/modelo-de-amenazas). Están dentro del alcance los problemas de **esta librería**, por ejemplo:

- Tráfico (requests, DNS) que sale por fuera del proxy SOCKS cuando la librería indica que va por Tor.
- Exposición o manejo inseguro de credenciales del ControlPort (password, cookie).
- Ejecución de código o lectura de archivos no intencionada a partir de input controlado por un tercero.
- Fallas en las políticas de enrutamiento que filtren la IP real.

Quedan **fuera** del alcance:

- Limitaciones inherentes de Tor o del protocolo (correlación de tráfico, nodos de salida maliciosos, etc.).
- Vulnerabilidades en Tor, `httpx`, `socksio`, `stem` u otras dependencias: reportalas a sus proyectos (avisanos si nos afectan de forma particular).
- Configuraciones inseguras del usuario (por ejemplo, ControlPort expuesto a la red sin autenticación).
