# Troubleshooting

## "ControlSocketError: Cannot connect to Tor's control port" / "TorNotReadyError: Tor is not ready"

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

## "ControlAuthError: Tor rejected authentication" / "Cannot read Tor's auth cookie"

Tor está corriendo pero no acepta las credenciales: el password no coincide con el
`HashedControlPassword` del `torrc`, o tu usuario no puede leer el archivo de cookie (en Debian y
Ubuntu hay que pertenecer al grupo `debian-tor`). Esperar no lo arregla, por eso se informa como
error de autenticación y no como "Tor no está listo".

## Tor recién iniciado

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

## "IPFetchError: Failed to fetch IP address"

**Causas:**
- Tor no está ruteando el tráfico correctamente
- Problema de conectividad general
- Sitio de verificación de IP bloqueado

**Solución:**
1. Verificá que Tor esté corriendo
2. Probá manualmente: `curl --proxy socks5h://127.0.0.1:9050 https://api.ipify.org`
3. Si falla, verificá la configuración de Tor

## Puertos personalizados no funcionan

Si cambiaste los puertos en `torrc`, asegurate de reiniciar Tor:

```bash
# macOS
brew services restart tor

# Linux
sudo systemctl restart tor
```

## La rotación no cambia la IP

Tor tiene un conjunto finito de nodos de salida y puede asignarte el mismo dos veces seguidas. Si
necesitás que cambie, usá `wait_for_new_ip()`, que rota hasta ver una IP distinta.

Si la IP no cambia nunca, revisá que los requests salgan por el cliente de la librería
(`client.request()`, `client.get_ip()`). Un cliente HTTP propio configurado con `client.proxy_url`
mantiene sus conexiones abiertas en el circuito anterior: cerralo y creá uno nuevo después de cada
`rotate()`.

## Logging para debugging

Habilitá logs detallados para ver qué está pasando:

```python
import logging

logging.basicConfig(
    level=logging.DEBUG, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
```
