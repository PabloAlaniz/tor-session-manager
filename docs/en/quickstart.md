# Quickstart

## Basic usage

```python
from tor_session_manager import TorClient

with TorClient() as client:
    print(f"Current IP: {client.get_ip()}")
    
    client.rotate()  # Get a new circuit
    
    print(f"New IP: {client.get_ip()}")
```

## One-liner

```python
from tor_session_manager import rotate_and_get_ip

nueva_ip = rotate_and_get_ip()
print(f"New IP: {nueva_ip}")
```

## Requests through Tor

```python
from tor_session_manager import TorClient

with TorClient() as client:
    response = client.request("https://httpbin.org/ip")  # an httpx.Response
    print(response.json())
```

To use your own HTTP client, `client.proxy_url` is the `socks5h://` URL of the SOCKS port
(DNS resolved by Tor) and `client.proxies` is the same value in the shape `requests` expects:

```python
import httpx

with httpx.Client(proxy=client.proxy_url, trust_env=False) as http:
    http.get("https://httpbin.org/ip")

# requests still works if you have it installed with SOCKS: pip install "requests[socks]"
requests.get("https://httpbin.org/ip", proxies=client.proxies, timeout=30)
```

## Scraping with rotation

```python
import time
from tor_session_manager import TorClient


def scrape_con_rotacion(urls: list[str], delay: float = 1.0):
    """Scrape URLs with automatic IP rotation and rate limiting."""
    resultados = []

    with TorClient() as client:
        for i, url in enumerate(urls):
            # Rotate every 10 requests
            if i > 0 and i % 10 == 0:
                client.rotate()
                print(f"Rotated to new IP: {client.get_ip()}")

            # Polite delay between requests
            time.sleep(delay)

            response = client.request(url, timeout=30)
            resultados.append(response.text)

    return resultados
```

## More examples

[`examples/`](https://github.com/PabloAlaniz/tor-session-manager/tree/main/examples) has complete scripts (rotation, exit by country, retrying
on blocks, pool, async) and a Docker Compose setup with Tor already configured, so you can try
things out without touching the `torrc` on your machine.
