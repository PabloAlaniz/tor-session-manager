# Routing policy

All of the library's HTTP clients (`TorClient`, `TorClientAsync` and the lanes of
`CircuitPool`) come from `tor_session_manager.transport` and use `socks5h://127.0.0.1:<port>`
with `trust_env=False`:

- The destination name travels to the proxy and is resolved by Tor; never by the local resolver.
- `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, `NO_PROXY` (and their lowercase variants), `.netrc`,
  `SSL_CERT_FILE` and `SSL_CERT_DIR` change neither the route nor what is sent, not even on
  redirects, which are followed by the same client.
- If SOCKS is unavailable, the request fails; it is not retried over a direct connection.
  The fallback IP checkers keep the same route.

`request(...)` and `request_with_retry(...)`, in both clients, reject the `proxies`, `proxy`,
`mounts` and `transport` arguments with `ValueError`, even when they are `None`. Choose the port
with `socks_port` when creating the client. For a custom CA, pass `verify="/path/ca.pem"` (or an
`ssl.SSLContext`) when creating the client; don't disable TLS verification.

The tests for this policy run against a fake SOCKS5 proxy that records every tunnel, and
check that the destination travels as a name (not as a locally resolved IP), on redirects and in
async as well.

This policy covers the clients managed by the library. `client.proxy_url` and
`client.proxies` don't harden an external client: if you build your own, pass it `trust_env=False`
and don't add per-request overrides. The configured proxy
must be a trusted Tor: this routing doesn't guarantee anonymity, nor does it prove by
itself that the SOCKS server belongs to Tor.
