# Migrating from 1.x to 2.0

2.0 changes the HTTP stack from `requests` + `aiohttp` to `httpx`, replaces `stem` with the
library's own control port client and requires Python 3.11+.

::: warning 1.x is deprecated
It no longer receives releases or security fixes. Everything new ships in 2.x.
:::

## Summary

| Before (1.x) | Now (2.0) |
|---|---|
| `request()` returned `requests.Response` | Returns `httpx.Response`: same `status_code`, `headers`, `text`, `content`, `json()` and `raise_for_status()` |
| `TorClientAsync.request()` returned `AsyncResponse` (the library's own dataclass) | Returns `httpx.Response`; `AsyncResponse` is now an alias of `httpx.Response` |
| `request(..., allow_redirects=False)` | `request(..., follow_redirects=False)` (redirects are followed by default, as before) |
| `request(..., verify="/ca.pem")` per request | `TorClient(verify="/ca.pem")` when creating the client |
| `pip install tor-session-manager[async]` | Async is included; the `[async]` extra still exists but is empty |
| `stem` was always installed | The default backend is the library's own; `stem` only with the `[stem]` extra |
| `requests.*` / `aiohttp.*` errors | `httpx.*` errors (`httpx.TransportError`, `httpx.HTTPStatusError`...) |
| A wrong password made `is_ready()` return `False` | `is_ready()` and `with TorClient()` raise `ControlAuthError` |
| A command rejected by Tor surfaced as `TorConnectionError` or as a `stem` exception | It surfaces as `ControlReplyError`, which is not a `TorConnectionError` (see [Exceptions](./exceptions.md)) |
| `launch_bridged_tor()` raised `OSError` | Raises `TorLaunchError`, which is also an `OSError` |
| `control_backend="stem"` | Still works with the `[stem]` extra, but is deprecated |
| Exit fingerprints of any length | `set_exit_nodes(fingerprints=...)` requires 40 hexadecimal digits |
| Unknown transports were looked up in the `PATH` | You have to pass their binary in `transport_paths` |
| `CircuitPool.pinned_proxies` for `requests` | Unchanged; plus `pinned_proxy_url` and `PooledCircuit.proxy_url` for `httpx` |
| Python 3.10 | Python 3.11+ |

`client.proxies` and `pool.pinned_proxies` still return the same dict as always, so code that uses
`requests` on its own with those proxies doesn't change (it needs `requests[socks]` installed).

## Responses: from `requests` to `httpx`

`request()` returns an `httpx.Response`. The most commonly used parts don't change (`status_code`,
`headers`, `text`, `content`, `json()`, `raise_for_status()`), but there are differences that break
existing code:

| `requests` | `httpx` |
|---|---|
| `response.ok` | `response.is_success` |
| `response.url` is a `str` | It is an `httpx.URL`; use `str(response.url)` |
| `response.iter_content()` | `response.iter_bytes()` |
| `request(..., stream=True)` | Not available in `request()`; for large downloads use your own `httpx` client with `client.proxy_url` |
| `request(..., data=b"...")` with bytes | `request(..., content=b"...")` |

Besides `proxies`, `request()` also rejects the `proxy`, `mounts` and `transport` options.

In the pool, `PooledCircuit.session` went from `requests.Session` to `httpx.Client`.

## Rotation

`rotate()` now discards the open connections and the session cookies, so that the new identity
isn't linked to the previous one. If your code rotated while keeping a login, you have to
authenticate again after rotating.

It also respects Tor's interval: at least 10 seconds pass between two rotations of the same client,
because Tor doesn't serve `NEWNYM` more often than that.

## Data types

`CircuitInfo`, `RelayInfo` and `CircuitHealth` use `slots`: they no longer accept attributes that
aren't declared.

## If the new controller gives you trouble

The previous backend is still available in the sync client for the duration of the transition:

```bash
pip install "tor-session-manager[stem]"
```

```python
client = TorClient(control_backend="stem")
```

It is deprecated. If you need it because of a problem with the library's own client,
[open an issue](https://github.com/PabloAlaniz/tor-session-manager/issues) with the details.
