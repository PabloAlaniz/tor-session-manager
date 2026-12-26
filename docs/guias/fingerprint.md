# Headers, pacing y fingerprint TLS

## Anti-fingerprint: rotación de headers + pacing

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

Los perfiles imitan versiones recientes de Chrome, Firefox y Safari. El `sec-ch-ua` de Chrome se
calcula a partir de la versión con la misma regla que usa Chromium, así que siempre coincide con el
`User-Agent`.

Un navegador anuncia que acepta `br` y `zstd`, pero `httpx` solo los decodifica si están instalados
`brotli` y `zstandard`. `HeaderRotator` anuncia en `Accept-Encoding` solo lo que tu instalación
puede decodificar. Para anunciar lo mismo que el navegador:

```bash
pip install "httpx[brotli,zstd]"
```

También podés usar los componentes sueltos: `HeaderRotator` (round-robin sobre `BROWSER_PROFILES`,
o `shuffle=True`) y `RateLimiter` (pacing por host con `acquire()`/`record()`).

## Imitar el fingerprint TLS de un navegador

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
