# Configurar Tor

La librería no trae Tor: controla uno que ya está corriendo en la misma máquina. Necesita dos
puertos en `127.0.0.1`:

- el **puerto SOCKS** (9050 por defecto), por donde sale el tráfico;
- el **puerto de control** (9051 por defecto), por donde se le pide a Tor que rote, se consulta el
  estado de los circuitos y se elige el nodo de salida. Viene deshabilitado y hay que activarlo.

## Instalar y habilitar el puerto de control

Agregá estas dos líneas al `torrc` y reiniciá Tor:

```
ControlPort 9051
CookieAuthentication 1
```

**macOS (Homebrew):**

```bash
brew install tor
# El torrc está en /opt/homebrew/etc/tor/torrc (Apple Silicon)
# o en /usr/local/etc/tor/torrc (Intel)
brew services restart tor
```

**Linux (Debian/Ubuntu):**

```bash
sudo apt install tor
# El torrc está en /etc/tor/torrc
sudo systemctl restart tor
```

**Windows:** instalá el *Expert Bundle* desde
[torproject.org](https://www.torproject.org/download/tor/) y editá el `torrc` que usa.

**Tor Browser:** trae su propio Tor, que escucha en **9150** (SOCKS) y **9151** (control) mientras
el navegador está abierto. Sirve para probar:

```python
client = TorClient(socks_port=9150, control_port=9151)
```

## Autenticación

El puerto de control permite reconfigurar Tor, así que siempre conviene que pida autenticación.
El cliente usa, en este orden, lo que Tor ofrezca:

1. sin autenticación, si Tor no la pide;
2. password, si pasaste uno;
3. cookie (`SAFECOOKIE`).

### Cookie (recomendada)

Con `CookieAuthentication 1`, Tor escribe un archivo con una clave aleatoria y acepta a quien pueda
leerlo. No hay nada que configurar en el cliente:

```python
client = TorClient()
```

Tu usuario tiene que poder leer ese archivo. En Debian y Ubuntu pertenece al usuario `debian-tor`,
así que hay que sumarse al grupo:

```bash
sudo usermod -aG debian-tor "$USER"   # y volver a iniciar sesión
```

Si aun así no se puede leer, permití la lectura por grupo en `/etc/tor/torrc`:

```
CookieAuthFileGroupReadable 1
```

Si no, el error es `ControlAuthError: Cannot read Tor's auth cookie`.

La librería solo usa `SAFECOOKIE`, donde ninguna de las dos partes envía la clave. No usa el método
`COOKIE` en claro.

### Password

Generá el hash y ponelo en el `torrc`:

```bash
tor --hash-password "tu_password"
# imprime algo como 16:872860B7...EC4C
```

```
ControlPort 9051
HashedControlPassword 16:<el hash que imprimió>
```

```python
client = TorClient(password="tu_password")
```

En la CLI, evitá `--password`: queda a la vista en la lista de procesos. Usá `--password-file` o la
variable `TOR_CONTROL_PASSWORD` (ver [CLI](./cli.md)).

## Puertos personalizados

```python
client = TorClient(
    control_port=9151,  # Puerto de control no estándar
    socks_port=9150,  # Puerto SOCKS no estándar
)
```

Tienen que coincidir con `ControlPort` y `SocksPort` del `torrc`.

## Tor en otro host o por socket Unix

Por defecto `TorClient` se conecta a `127.0.0.1`. Se puede cambiar:

```python
# Tor en otra máquina o en otro contenedor de la misma red
client = TorClient(control_host="tor", socks_host="tor", password="...")

# Puerto de control por socket Unix (torrc: ControlSocket /run/tor/control)
client = TorClient(control_socket="/run/tor/control")
```

- **Las dos conexiones van sin cifrar.** Contra otro host, el password del puerto de control, los
  comandos y tu tráfico hasta Tor cruzan la red en claro. Usalo solo en una red que controlás (la red
  interna de Docker Compose, una VPN), nunca por internet.
- **La cookie se lee del disco local.** Con Tor en otra máquina no hay archivo de cookie que leer:
  usá password.
- **El socket Unix es solo para el puerto de control.** El tráfico sigue yendo al puerto SOCKS.
  Los permisos del archivo del socket deciden quién puede controlar Tor.

## Tor en un contenedor

Si Tor corre en Docker y tu código afuera, publicá los dos puertos solo en la interfaz local y usá
password, porque el archivo de cookie queda dentro del contenedor:

```bash
docker run -p 127.0.0.1:9050:9050 -p 127.0.0.1:9051:9051 ...
```

Dentro del contenedor Tor tiene que escuchar en todas las interfaces (`SocksPort 0.0.0.0:9050`,
`ControlPort 0.0.0.0:9051`) con `HashedControlPassword`.

## No expongas el puerto de control

Quien llega al puerto de control y se autentica puede cambiar la configuración de Tor, incluido
por dónde sale tu tráfico. Dejalo en `127.0.0.1`, con autenticación, y nunca lo publiques en una
interfaz de red.

## Opciones de Tor que la librería da por sentadas

- **`IsolateSOCKSAuth`** (activa por defecto en `SocksPort`): hace que conexiones con credenciales
  SOCKS distintas usen circuitos distintos. De eso depende el [pool de circuitos](./guias/pool.md).
  No la desactives.
- **`ExitNodes` y `StrictNodes`**: [elegir el nodo de salida](./guias/nodo-de-salida.md) las cambia
  en el Tor que está corriendo. El cambio afecta a todas las aplicaciones que usen ese Tor y dura
  hasta que se limpia con `reset_exit_nodes()` o se reinicia Tor.

## Verificar la instalación

```bash
tor-session status
```

Revisa por separado el controlador, la autenticación, el bootstrap, el puerto SOCKS y la salida a
Internet, y dice cuál falla. Desde Python:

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

`is_ready()` devuelve `False` si Tor no está corriendo o todavía no terminó de conectarse, y lanza
`ControlAuthError` si está corriendo pero rechaza las credenciales.

## Logging

Para ver qué hace la librería:

```python
import logging

logging.basicConfig(level=logging.DEBUG)
```

Si algo no funciona, seguí con [Troubleshooting](./troubleshooting.md).
