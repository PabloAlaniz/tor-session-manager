# Qué garantiza y qué no

Esta página resume contra qué protege la librería y contra qué no. Rotar la IP no es lo mismo que
ser anónimo, y conviene saber dónde está el límite antes de depender de ella.

## Qué garantiza

- **Todo el tráfico de la librería sale por Tor.** Los clientes HTTP que crea usan el puerto SOCKS
  con `socks5h`. No hay fallback a una conexión directa: si Tor no está, el request falla.
- **El DNS se resuelve dentro de Tor.** El nombre del destino viaja al proxy; tu resolver local no
  ve a qué sitios te conectás.
- **El entorno no cambia la ruta.** `HTTP_PROXY`, `ALL_PROXY`, `NO_PROXY`, `.netrc` y las variables
  de certificados se ignoran, y `request()` rechaza las opciones que redirigirían el request.
- **Rotar separa identidades dentro del cliente.** `rotate()` pide circuitos nuevos y descarta las
  conexiones abiertas y las cookies de la sesión, para que lo que venga después no quede atado a
  lo anterior.
- **La cookie del puerto de control no viaja.** La autenticación por cookie usa `SAFECOOKIE`.

El detalle de cómo se arma cada cliente está en [Política de enrutamiento](./enrutamiento.md).

## Qué no garantiza

- **Anonimato.** Tor reduce lo que un observador puede vincular con vos; no lo elimina. La librería
  no agrega protección contra correlación de tráfico ni contra un adversario que observe los dos
  extremos.
- **Nodos de salida honestos.** El exit ve el tráfico que no va cifrado y puede modificarlo. Usá
  HTTPS y no desactives la verificación de certificados.
- **Lo que revele tu propio código.** Un token de sesión, un usuario o un parámetro identificador
  te vinculan aunque cambie la IP. Las cookies que pasás a mano en un request también.
- **Tu propio cliente HTTP.** Si usás `client.proxy_url` con un cliente tuyo, sus conexiones y sus
  cookies sobreviven a `rotate()`: cerralo y creá uno nuevo después de rotar. Y si lo configurás
  con `socks5://` en vez de `socks5h://`, el DNS se resuelve localmente.
- **Parecer un navegador.** La rotación de headers cambia `User-Agent` y afines, pero el handshake
  TLS y HTTP/2 sigue siendo el de `httpx`. Para imitar el de un navegador está `impersonate`; aun
  así, un sitio que ejecuta JavaScript puede distinguirte. Ver
  [Headers, pacing y TLS](./guias/fingerprint.md).
- **Una IP nueva en cada rotación.** Tor puede elegir el mismo exit dos veces. Si necesitás que
  cambie, usá `wait_for_new_ip()`.
- **Aislamiento respecto de otras aplicaciones.** El Tor del sistema es compartido:
  - `NEWNYM` rota los circuitos de todas las aplicaciones que lo usan;
  - `set_exit_nodes()` cambia `ExitNodes` para todas, hasta que se limpia;
  - las conexiones sin credenciales SOCKS comparten circuitos con las de otras aplicaciones. Los
    lanes del [pool](./guias/pool.md) sí usan credenciales propias.

## Servicios de terceros que se contactan

Algunas funciones hacen requests propios, siempre a través de Tor:

| Función | Servicio |
|---|---|
| `get_ip()`, `wait_for_new_ip()`, `new_circuit(verify=True)`, `tor-session ip` y `rotate` | `api.ipify.org`, y como alternativas `ifconfig.me`, `icanhazip.com` y `httpbin.org` |
| `measure_latency()`, `measure_throughput()`, `benchmark()`, `pool.benchmark()` | `check.torproject.org` (latencia) y `speed.cloudflare.com` (throughput), salvo que pases otra URL |
| `tor-session status` | Los checkers de IP, para comprobar la salida a Internet, y los dos servicios de arriba para el benchmark |

Esos servicios ven la IP del exit, no la tuya. Los del benchmark se pueden reemplazar pasando
`url`, `latency_url` o `throughput_url`.

## El puerto de control

Quien puede autenticarse en el puerto de control puede reconfigurar Tor. La librería asume que:

- escucha solo en `127.0.0.1` o en un socket Unix, y pide autenticación (ver
  [Configurar Tor](./configurar-tor.md)). Con `control_host` o `socks_host` apuntando a otra
  máquina, el password, los comandos y el tráfico hasta Tor viajan sin cifrar por esa red: quien
  pueda leerla ve a qué te conectás, y quien pueda modificarla puede controlar tu Tor;
- lo que escucha en ese puerto es realmente tu Tor. Si otro proceso local ocupa el puerto, la
  autenticación por cookie no le entrega la clave, pero un **password sí viaja** en el comando de
  autenticación. Preferí cookie.

## Entradas que no controlás

Si tu aplicación recibe de terceros bridge lines, fingerprints de relays o códigos de país, la
librería los valida antes de pasarlos a Tor: un fingerprint tiene que ser de 40 dígitos
hexadecimales, y el nombre de transport de una bridge line nunca decide qué binario se ejecuta.
Las URLs que le pases a `request()` no se filtran: validalas vos si vienen de afuera.

## Reportar un problema de seguridad

Si encontrás una forma de que el tráfico salga por fuera de Tor, o cualquier otra falla de lo que
esta página dice garantizar, reportalo en privado según la
[Política de Seguridad](https://github.com/PabloAlaniz/tor-session-manager/blob/main/SECURITY.md).
