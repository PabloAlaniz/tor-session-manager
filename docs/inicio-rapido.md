# Inicio rápido

## Uso Básico

```python
from tor_session_manager import TorClient

with TorClient() as client:
    print(f"IP actual: {client.get_ip()}")
    
    client.rotate()  # Obtener nuevo circuito
    
    print(f"Nueva IP: {client.get_ip()}")
```

## One-liner

```python
from tor_session_manager import rotate_and_get_ip

nueva_ip = rotate_and_get_ip()
print(f"Nueva IP: {nueva_ip}")
```

## Requests a través de Tor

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

## Scraping con Rotación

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

## Más ejemplos

En [`examples/`](https://github.com/PabloAlaniz/tor-session-manager/tree/main/examples) hay scripts completos (rotación, exit por país, reintento
ante bloqueos, pool, async) y un Docker Compose con Tor ya configurado, para probar sin tocar el
`torrc` de tu máquina.
