# Installation

```bash
pip install tor-session-manager
```

Requires Python 3.11+. The only dependency is [`httpx`](https://www.python-httpx.org/) (with
`socksio` for SOCKS); the async client is included. Optional extras:

- `tor-session-manager[impersonate]`: mimic the TLS/HTTP2 fingerprint of a real browser with
  [`curl_cffi`](https://github.com/lexiforest/curl_cffi), `TorClient(impersonate="chrome")`.
- `tor-session-manager[stem]`: the previous control backend, `TorClient(control_backend="stem")`.

> 🔄 **Coming from 1.x?** See [Migrating to 2.0](./migration-2.0.md).
