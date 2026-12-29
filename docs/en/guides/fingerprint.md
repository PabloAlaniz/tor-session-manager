# Headers, pacing and TLS fingerprint

## Anti-fingerprinting: header rotation + pacing

Rotating the IP isn't enough if every request carries the same `User-Agent`: that fingerprint
identifies you all the same. `TorClient` can rotate coherent header profiles (from real browsers)
and pace requests per host, with adaptive backoff on 429:

```python
client = TorClient(
    rotate_headers=True, rate_limit=1.0
)  # 1s minimum between requests per host

with client:
    # request() injects a different header profile per request and respects the pace
    r1 = client.request("https://example.com/a")
    r2 = client.request(
        "https://example.com/b"
    )  # waits ~1s; if the host returns 429, the pace widens
```

The profiles mimic recent versions of Chrome, Firefox and Safari. Chrome's `sec-ch-ua` is computed
from the version using the same rule Chromium uses, so it always matches the `User-Agent`.

A browser advertises that it accepts `br` and `zstd`, but `httpx` only decodes them if `brotli` and
`zstandard` are installed. `HeaderRotator` advertises in `Accept-Encoding` only what your
installation can decode. To advertise the same as the browser:

```bash
pip install "httpx[brotli,zstd]"
```

You can also use the components on their own: `HeaderRotator` (round-robin over
`BROWSER_PROFILES`, or `shuffle=True`) and `RateLimiter` (per-host pacing with
`acquire()`/`record()`).

## Impersonating a browser's TLS fingerprint

`httpx` uses the stdlib's `ssl`, so the handshake's **JA3/TLS and HTTP/2 fingerprint is fixed** and
gives away that you are not a browser, even if you rotate headers. With the `[impersonate]` extra
the transport switches to [`curl_cffi`](https://github.com/lexiforest/curl_cffi), which reproduces
a real browser's handshake:

```bash
pip install "tor-session-manager[impersonate]"
```

```python
with TorClient(impersonate="chrome") as client:
    client.request("https://example.com")  # Chrome's handshake and headers, through Tor

async with TorClientAsync(impersonate="safari") as client:
    await client.request("https://example.com")
```

- The routing policy is the same: `socks5h` (the name is resolved by Tor), no environment
  variables, and on top of that libcurl has `NOPROXY` pinned to empty so that its own reading of
  `NO_PROXY` can't bypass the proxy. The tests check this against the fake SOCKS5 proxy, also with
  `NO_PROXY=*`.
- `CircuitPool` lanes also impersonate the browser and keep their isolation.
- It can't be combined with `rotate_headers=True` (the impersonated browser already sends its own
  headers): it raises `ValueError`.
- Responses and errors are `curl_cffi`'s (`curl_cffi.requests.Response`), with the same
  `status_code`, `headers`, `text`, `content`, `json()` and `raise_for_status()`. `request()`
  accepts `follow_redirects` and `content` as in httpx; the rest of the kwargs go to curl_cffi.
- `verify` accepts `True`/`False` or the path to a CA bundle (not an `ssl.SSLContext`).
