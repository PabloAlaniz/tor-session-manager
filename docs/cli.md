# CLI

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
machine-readable). Si Tor no escucha en `127.0.0.1`: `--control-host`, `--socks-host` y
`--control-socket RUTA` (socket Unix de control, en vez de host y puerto).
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
