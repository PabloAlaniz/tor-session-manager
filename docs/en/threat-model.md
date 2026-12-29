# What it guarantees and what it doesn't

This page summarizes what the library protects against and what it doesn't. Rotating your IP is not
the same as being anonymous, and it's worth knowing where the line is before you depend on it.

## What it guarantees

- **All of the library's traffic goes through Tor.** The HTTP clients it creates use the SOCKS port
  with `socks5h`. There is no fallback to a direct connection: if Tor isn't there, the request fails.
- **DNS is resolved inside Tor.** The destination name travels to the proxy; your local resolver
  doesn't see which sites you connect to.
- **The environment doesn't change the route.** `HTTP_PROXY`, `ALL_PROXY`, `NO_PROXY`, `.netrc` and
  the certificate variables are ignored, and `request()` rejects the options that would redirect the
  request.
- **Rotating separates identities within the client.** `rotate()` asks for new circuits and discards
  the open connections and the session cookies, so that whatever comes next isn't tied to what came
  before.
- **The control port cookie never travels.** Cookie authentication uses `SAFECOOKIE`.

The details of how each client is built are in [Routing policy](./routing.md).

## What it doesn't guarantee

- **Anonymity.** Tor reduces what an observer can link to you; it doesn't eliminate it. The library
  adds no protection against traffic correlation or against an adversary watching both ends.
- **Honest exit nodes.** The exit sees any traffic that isn't encrypted and can modify it. Use
  HTTPS and don't disable certificate verification.
- **Whatever your own code reveals.** A session token, a username or an identifying parameter link
  you even if the IP changes. So do the cookies you pass by hand in a request.
- **Your own HTTP client.** If you use `client.proxy_url` with a client of your own, its connections
  and cookies survive `rotate()`: close it and create a new one after rotating. And if you configure
  it with `socks5://` instead of `socks5h://`, DNS is resolved locally.
- **Looking like a browser.** Header rotation changes `User-Agent` and related headers, but the TLS
  and HTTP/2 handshake is still `httpx`'s. To imitate a browser's handshake there is `impersonate`;
  even so, a site that runs JavaScript can tell you apart. See
  [Headers, pacing and TLS](./guides/fingerprint.md).
- **A new IP on every rotation.** Tor may pick the same exit twice. If you need it to change, use
  `wait_for_new_ip()`.
- **Isolation from other applications.** The system Tor is shared:
  - `NEWNYM` rotates the circuits of every application that uses it;
  - `set_exit_nodes()` changes `ExitNodes` for all of them, until it is cleared;
  - connections without SOCKS credentials share circuits with those of other applications. The
    lanes of the [pool](./guides/pool.md) do use their own credentials.

## Third-party services that are contacted

Some functions make requests of their own, always through Tor:

| Function | Service |
|---|---|
| `get_ip()`, `wait_for_new_ip()`, `new_circuit(verify=True)`, `tor-session ip` and `rotate` | `api.ipify.org`, and as alternatives `ifconfig.me`, `icanhazip.com` and `httpbin.org` |
| `measure_latency()`, `measure_throughput()`, `benchmark()`, `pool.benchmark()` | `check.torproject.org` (latency) and `speed.cloudflare.com` (throughput), unless you pass another URL |
| `tor-session status` | The IP checkers, to verify Internet access, and the two services above for the benchmark |

Those services see the exit's IP, not yours. The benchmark ones can be replaced by passing
`url`, `latency_url` or `throughput_url`.

## The control port

Whoever can authenticate to the control port can reconfigure Tor. The library assumes that:

- it listens only on `127.0.0.1` or on a Unix socket, and requires authentication (see
  [Configuring Tor](./configuring-tor.md)). With `control_host` or `socks_host` pointing to another
  machine, the password, the commands and the traffic up to Tor travel unencrypted over that
  network: whoever can read it sees what you connect to, and whoever can modify it can control your
  Tor;
- what listens on that port really is your Tor. If another local process takes over the port,
  cookie authentication doesn't hand it the key, but a **password does travel** in the
  authentication command. Prefer the cookie.

## Input you don't control

If your application receives bridge lines, relay fingerprints or country codes from third parties,
the library validates them before passing them to Tor: a fingerprint must be 40 hexadecimal digits,
and the transport name of a bridge line never decides which binary gets executed. The URLs you pass
to `request()` are not filtered: validate them yourself if they come from outside.

## Reporting a security issue

If you find a way for traffic to leave outside of Tor, or any other failure of what this page
claims to guarantee, report it privately following the
[Security Policy](https://github.com/PabloAlaniz/tor-session-manager/blob/main/SECURITY.md).
