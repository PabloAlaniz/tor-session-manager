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

With ``impersonate`` (the optional ``[impersonate]`` extra) the client is a
``curl_cffi`` session instead, which reproduces a real browser's TLS and HTTP/2
fingerprint. The same policy applies: ``socks5h``, ``trust_env=False``, and
libcurl's own ``NO_PROXY`` lookup pinned to "no exceptions".
"""

import ssl
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, cast
from urllib.parse import quote

import httpx

# What ``verify`` accepts: True (system CAs via certifi), a CA bundle path, or an
# ``ssl.SSLContext``. Disabling verification is possible but never the default.
Verify = bool | str | ssl.SSLContext

SOCKS_HOST = "127.0.0.1"

# Request keywords that would re-route a request away from Tor.
FORBIDDEN_REQUEST_KWARGS = frozenset({"proxies", "proxy", "mounts", "transport"})

# Per-request options accepted with ``impersonate``. curl_cffi takes many more,
# some of which change the route, the proxy credentials or TLS verification
# (``proxy_auth``, ``interface``, ``verify``, ``curl_options``...), so only
# these go through.
IMPERSONATE_REQUEST_KWARGS = frozenset(
    {
        "params",
        "headers",
        "cookies",
        "json",
        "data",
        "files",
        "multipart",
        "auth",
        "allow_redirects",
        "max_redirects",
        "referer",
        "accept_encoding",
        "default_headers",
        "default_encoding",
        "stream",
        "discard_cookies",
    }
)


def proxy_url(
    socks_port: int,
    username: str | None = None,
    password: str | None = None,
    host: str = SOCKS_HOST,
) -> str:
    """The ``socks5h://`` URL for Tor's SOCKS port, optionally with credentials.

    Distinct credentials make Tor (``IsolateSOCKSAuth``, on by default) use a
    distinct circuit. ``host`` is where Tor listens (localhost by default).
    """
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"  # IPv6 literal
    auth = ""
    if username is not None:
        auth = quote(username, safe="") + ":" + quote(password or "", safe="") + "@"
    return f"socks5h://{auth}{host}:{socks_port}"


def proxies_dict(url: str) -> dict[str, str]:
    """A ``{"http": url, "https": url}`` mapping, the shape requests expects."""
    return {"http": url, "https": url}


def reject_proxy_overrides(kwargs: dict[str, Any], owner: str) -> None:
    """Refuse request options that would route a request away from Tor."""
    overrides = FORBIDDEN_REQUEST_KWARGS.intersection(kwargs)
    if overrides:
        raise ValueError(
            f"{owner} does not allow proxy overrides ({', '.join(sorted(overrides))})"
        )


_IMPERSONATE_HINT = (
    "impersonate requires the optional extra: "
    "pip install 'tor-session-manager[impersonate]'"
)


def _curl_session(kind: str, proxy: str, verify: Verify, impersonate: str) -> Any:
    """A curl_cffi ``Session`` or ``AsyncSession`` routed through ``proxy``."""
    try:
        from curl_cffi import CurlOpt
        from curl_cffi import requests as curl_requests
    except ImportError as error:
        raise ImportError(_IMPERSONATE_HINT) from error
    if isinstance(verify, ssl.SSLContext):
        raise ValueError("impersonate accepts verify=True/False or a CA bundle path")
    return getattr(curl_requests, kind)(
        proxy=proxy,
        impersonate=impersonate,
        verify=verify,
        trust_env=False,
        allow_redirects=True,
        # libcurl reads NO_PROXY from the environment on its own; an explicit
        # empty list means no host ever bypasses the proxy.
        curl_options={CurlOpt.NOPROXY: b""},
    )


def make_client(
    proxy: str, verify: Verify = True, impersonate: str | None = None
) -> httpx.Client:
    """A blocking client whose every request goes through ``proxy``.

    With ``impersonate`` (e.g. ``"chrome"``) it is a ``curl_cffi`` session with
    the same core API (``get``, ``request``, ``close``) and responses.
    """
    if impersonate:
        # Same core API and responses; typed as httpx for the common surface.
        return cast(httpx.Client, _curl_session("Session", proxy, verify, impersonate))
    return httpx.Client(
        proxy=proxy, verify=verify, trust_env=False, follow_redirects=True
    )


def make_async_client(
    proxy: str, verify: Verify = True, impersonate: str | None = None
) -> httpx.AsyncClient:
    """An asyncio client whose every request goes through ``proxy``."""
    if impersonate:
        return cast(
            httpx.AsyncClient,
            _curl_session("AsyncSession", proxy, verify, impersonate),
        )
    return httpx.AsyncClient(
        proxy=proxy, verify=verify, trust_env=False, follow_redirects=True
    )


def adapt_request_kwargs(
    kwargs: dict[str, Any], impersonate: str | None
) -> dict[str, Any]:
    """Accept the httpx spelling of the common options on a curl_cffi session.

    Raises:
        ValueError: With ``impersonate``, for an option outside
            :data:`IMPERSONATE_REQUEST_KWARGS`.
    """
    if not impersonate:
        return kwargs
    kwargs = dict(kwargs)
    if "follow_redirects" in kwargs:
        kwargs["allow_redirects"] = kwargs.pop("follow_redirects")
    if "content" in kwargs:
        kwargs["data"] = kwargs.pop("content")
    unsupported = set(kwargs) - IMPERSONATE_REQUEST_KWARGS
    if unsupported:
        raise ValueError(
            "Request options not allowed with impersonate: "
            + ", ".join(sorted(unsupported))
        )
    return kwargs


def _as_httpx(error: Exception, curl: Any) -> httpx.HTTPError:
    """The httpx exception that matches a curl_cffi one."""
    kinds: list[tuple[type, type[httpx.HTTPError]]] = [
        (curl.ConnectTimeout, httpx.ConnectTimeout),
        (curl.Timeout, httpx.ReadTimeout),
        (curl.ProxyError, httpx.ProxyError),
        (curl.TooManyRedirects, httpx.TooManyRedirects),
        (curl.ConnectionError, httpx.ConnectError),
    ]
    for curl_kind, httpx_kind in kinds:
        if isinstance(error, curl_kind):
            return httpx_kind(str(error))
    return httpx.TransportError(str(error))


@contextmanager
def httpx_errors(impersonate: str | None) -> Iterator[None]:
    """Raise a request's HTTP failures as httpx exceptions in both modes.

    A ``curl_cffi`` session raises its own exception types; here they become
    the matching ``httpx`` ones (the original stays as ``__cause__``), so
    ``except httpx.HTTPError`` works with or without ``impersonate``.
    """
    if not impersonate:
        yield
        return
    from curl_cffi.requests import exceptions as curl

    try:
        yield
    except curl.RequestException as error:
        raise _as_httpx(error, curl) from error


async def aclose(session: Any) -> None:
    """Close an httpx (``aclose``) or curl_cffi (``close``) async session."""
    close = getattr(session, "aclose", None) or session.close
    await close()
