# 🧅 Tor Session Manager

A lightweight Python library to manage Tor sessions and rotate circuits programmatically.

[![CI](https://github.com/PabloAlaniz/tor-session-manager/actions/workflows/ci.yml/badge.svg)](https://github.com/PabloAlaniz/tor-session-manager/actions/workflows/ci.yml)
[![PyPI version](https://img.shields.io/pypi/v/tor-session-manager.svg)](https://pypi.org/project/tor-session-manager/)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![OpenSSF Best Practices](https://www.bestpractices.dev/projects/19015/badge)](https://www.bestpractices.dev/projects/19015)

[Español](README.md) · **English**

📖 **Documentation:** <https://pabloalaniz.github.io/tor-session-manager/en/>

> ⚠️ **Legitimate use.** Intended for ethical scraping, security research, privacy testing
> and academic research. Always respect `robots.txt`, terms of service and rate
> limits. The author is not responsible for misuse.

## Installation

```bash
pip install tor-session-manager
```

Requires Python 3.11+ and a Tor running locally with the control port enabled. In your
`torrc`:

```
ControlPort 9051
CookieAuthentication 1
```

The steps for each operating system, custom ports and password authentication are
in [Configuring Tor](https://pabloalaniz.github.io/tor-session-manager/en/configuring-tor).

Optional extras: `tor-session-manager[impersonate]` (TLS fingerprint of a real browser) and
`tor-session-manager[stem]` (the previous control backend, deprecated).

> 🔄 **Coming from 1.x?** See
> [Migrating from 1.x to 2.0](https://pabloalaniz.github.io/tor-session-manager/en/migration-2.0).

## Usage

```python
from tor_session_manager import TorClient

with TorClient() as client:
    print(f"Current IP: {client.get_ip()}")

    client.rotate()  # new identity: another circuit, no previous cookies or connections
    print(f"New IP: {client.get_ip()}")

    response = client.request("https://check.torproject.org/api/ip")
    print(response.json())
```

Asynchronous, for concurrent requests:

```python
import asyncio
from tor_session_manager import TorClientAsync


async def main():
    async with TorClientAsync(max_concurrency=5) as client:
        responses = await client.gather_requests(["https://example.com"] * 10)
        print([r.status_code for r in responses if r is not None])


asyncio.run(main())
```

From the terminal:

```bash
tor-session status   # diagnostics: controller, authentication, bootstrap, proxy
tor-session ip       # current exit IP
tor-session rotate   # rotates and shows the new IP
```

## What's included

| | |
|---|---|
| [Verified rotation](https://pabloalaniz.github.io/tor-session-manager/en/guides/client) | `rotate()`, `wait_for_new_ip()`, IP checkers with fallback |
| [Circuits and quality](https://pabloalaniz.github.io/tor-session-manager/en/guides/circuits-and-quality) | Circuit inspection, exit country, latency and throughput |
| [Exit node](https://pabloalaniz.github.io/tor-session-manager/en/guides/exit-node) | Exit by country or by relay, `pinned_exit()` |
| [Circuit pool](https://pabloalaniz.github.io/tor-session-manager/en/guides/pool) | Isolated circuits in parallel and selection of the fastest one |
| [Blocking](https://pabloalaniz.github.io/tor-session-manager/en/guides/blocking) | Challenge detection and retry through another exit |
| [Async](https://pabloalaniz.github.io/tor-session-manager/en/guides/async) | `TorClientAsync` on top of httpx, Tor control in asyncio |
| [Bridges](https://pabloalaniz.github.io/tor-session-manager/en/guides/bridges) | obfs4, snowflake, meek and webtunnel with a Tor launched by the library |
| [Headers, pacing and TLS](https://pabloalaniz.github.io/tor-session-manager/en/guides/fingerprint) | Header profiles, per-host pacing, `impersonate` |
| [CLI](https://pabloalaniz.github.io/tor-session-manager/en/cli) and [pytest fixture](https://pabloalaniz.github.io/tor-session-manager/en/pytest) | `tor-session` with JSON output; `tor_client` for tests |

## What it guarantees and what it doesn't

All of the library's traffic goes out through Tor's SOCKS port with `socks5h`: DNS is resolved
inside Tor, there's no fallback to a direct connection, and proxy environment variables don't change
the route. That is not the same as anonymity: it doesn't protect you from malicious exits, from
traffic correlation or from whatever your own code reveals. The details are in
[What it guarantees and what it doesn't](https://pabloalaniz.github.io/tor-session-manager/en/threat-model).

## More

- [Troubleshooting](https://pabloalaniz.github.io/tor-session-manager/en/troubleshooting) and
  [exceptions](https://pabloalaniz.github.io/tor-session-manager/en/exceptions)
- [Ready-to-run examples](https://github.com/PabloAlaniz/tor-session-manager/tree/main/examples), with a Tor in Docker so you can try things out without touching
  your `torrc`
- [API reference](https://pabloalaniz.github.io/tor-session-manager/api/) and [architecture](https://pabloalaniz.github.io/tor-session-manager/en/architecture)
- [Changelog](https://github.com/PabloAlaniz/tor-session-manager/blob/main/CHANGELOG.md) and
  [roadmap](https://github.com/PabloAlaniz/tor-session-manager/blob/main/ROADMAP.md)

## Contributing

Contributions are welcome! Before opening an issue or pull request, read the
[contributing guide](https://github.com/PabloAlaniz/tor-session-manager/blob/main/CONTRIBUTING.md).

- Participating means accepting the
  [Code of Conduct](https://github.com/PabloAlaniz/tor-session-manager/blob/main/CODE_OF_CONDUCT.md).
- Vulnerabilities are reported privately according to the
  [Security Policy](https://github.com/PabloAlaniz/tor-session-manager/blob/main/SECURITY.md),
  not as a public issue.

## License

MIT License - see [LICENSE](https://github.com/PabloAlaniz/tor-session-manager/blob/main/LICENSE).

## Author

**Pablo Alaniz** - [@PabloAlaniz](https://github.com/PabloAlaniz)
