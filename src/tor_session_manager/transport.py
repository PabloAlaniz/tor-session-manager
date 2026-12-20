"""
HTTP clients routed through Tor.

Every HTTP client the library creates comes from here, so the routing policy
lives in one place:

- All traffic goes to Tor's SOCKS port with ``socks5h``: the hostname is sent
  to the proxy and resolved by the exit, never by the local resolver.
- ``trust_env=False``: ``HTTP(S)_PROXY``, ``ALL_PROXY``, ``NO_PROXY``, ``.netrc``
  and ``SSL_CERT_FILE``/``SSL_CERT_DIR`` cannot change where traffic goes or
  what it carries.
- Redirects are followed by the same client, so they stay on the proxy too.
"""

import ssl
from urllib.parse import quote

import httpx

# What ``verify`` accepts: True (system CAs via certifi), a CA bundle path, or an
# ``ssl.SSLContext``. Disabling verification is possible but never the default.
Verify = bool | str | ssl.SSLContext

SOCKS_HOST = "127.0.0.1"

# Request keywords that would re-route a request away from Tor.
FORBIDDEN_REQUEST_KWARGS = frozenset({"proxies", "proxy", "mounts", "transport"})


def proxy_url(
    socks_port: int, username: str | None = None, password: str | None = None
) -> str:
    """The ``socks5h://`` URL for Tor's SOCKS port, optionally with credentials.

    Distinct credentials make Tor (``IsolateSOCKSAuth``, on by default) use a
    distinct circuit.
    """
    auth = ""
    if username is not None:
        auth = quote(username, safe="") + ":" + quote(password or "", safe="") + "@"
    return f"socks5h://{auth}{SOCKS_HOST}:{socks_port}"


def proxies_dict(url: str) -> dict[str, str]:
    """A ``{"http": url, "https": url}`` mapping, the shape requests expects."""
    return {"http": url, "https": url}


def reject_proxy_overrides(kwargs: dict, owner: str) -> None:
    overrides = FORBIDDEN_REQUEST_KWARGS.intersection(kwargs)
    if overrides:
        raise ValueError(
            f"{owner} does not allow proxy overrides ({', '.join(sorted(overrides))})"
        )


def make_client(proxy: str, verify: Verify = True) -> httpx.Client:
    """A blocking client whose every request goes through ``proxy``."""
    return httpx.Client(
        proxy=proxy, verify=verify, trust_env=False, follow_redirects=True
    )


def make_async_client(proxy: str, verify: Verify = True) -> httpx.AsyncClient:
    """An asyncio client whose every request goes through ``proxy``."""
    return httpx.AsyncClient(
        proxy=proxy, verify=verify, trust_env=False, follow_redirects=True
    )
