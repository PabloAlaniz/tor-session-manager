# Instalación

```bash
pip install tor-session-manager
```

Requiere Python 3.11+. La única dependencia es [`httpx`](https://www.python-httpx.org/) (con
`socksio` para SOCKS); el cliente async viene incluido. Extras opcionales:

- `tor-session-manager[impersonate]`: imitar el fingerprint TLS/HTTP2 de un navegador real con
  [`curl_cffi`](https://github.com/lexiforest/curl_cffi), `TorClient(impersonate="chrome")`.
- `tor-session-manager[stem]`: el backend de control anterior, `TorClient(control_backend="stem")`.

> 🔄 **¿Venís de la 1.x?** Mirá [Migrar a 2.0](./migracion-2.0.md).
