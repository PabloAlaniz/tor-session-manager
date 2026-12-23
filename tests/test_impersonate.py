"""
The optional curl_cffi transport (``impersonate=...``) keeps the routing policy.

Same approach as ``test_proxy_policy``: a local fake SOCKS5 proxy records each
tunnel. libcurl resolves names in C, so the Python-level DNS guard cannot see
it; the proxy's record of the address type is what proves the name went to Tor.
"""

import asyncio
import socket
import ssl
import sys
import threading

import pytest

pytest.importorskip("curl_cffi")

from tor_session_manager.aio import TorClientAsync  # noqa: E402
from tor_session_manager.client import TorClient  # noqa: E402
from tor_session_manager.transport import make_client  # noqa: E402

pytestmark = pytest.mark.usefixtures("no_external_dns")

DOMAIN = 3


def _redirecting(http_response):
    def respond(host, path):
        if path == "/start":
            return http_response(
                302, headers={"Location": "http://redirect.invalid/end"}
            )
        return http_response(200, b"done")

    return respond


def test_sync_impersonation_routes_through_tor_with_remote_dns(
    hostile_environment, fake_socks, http_response
):
    proxy = fake_socks(_redirecting(http_response))
    client = TorClient(socks_port=proxy.port, impersonate="chrome")
    response = client.request("http://target.invalid/start", timeout=5)
    assert response.status_code == 200 and response.text == "done"
    assert [(c["host"], c["atyp"]) for c in proxy.connects] == [
        ("target.invalid", DOMAIN),
        ("redirect.invalid", DOMAIN),
    ]
    first = proxy.requests[0]["headers"]
    assert "Mozilla/5.0" in first["user-agent"]  # the imitated browser's headers
    assert all("authorization" not in r["headers"] for r in proxy.requests)


def test_https_tunnel_sends_the_hostname(hostile_environment, fake_socks):
    proxy = fake_socks()
    with pytest.raises(Exception):  # noqa: B017 - the fake proxy speaks no TLS
        TorClient(socks_port=proxy.port, impersonate="chrome").request(
            "https://target.invalid/", timeout=5
        )
    assert [(c["host"], c["atyp"], c["port"]) for c in proxy.connects] == [
        ("target.invalid", DOMAIN, 443)
    ]


def test_env_no_proxy_cannot_bypass_tor(monkeypatch, fake_socks):
    """A direct listener must see nothing even with NO_PROXY=* in the env."""
    monkeypatch.setenv("NO_PROXY", "*")
    monkeypatch.setenv("no_proxy", "*")
    monkeypatch.setenv("ALL_PROXY", "http://environment-proxy.invalid:8080")
    direct = socket.socket()
    direct.bind(("127.0.0.1", 0))
    direct.listen(1)
    direct.settimeout(1)
    reached = []

    def watch():
        try:
            conn, _ = direct.accept()
            reached.append(True)
            conn.close()
        except OSError:
            pass

    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    proxy = fake_socks()
    port = direct.getsockname()[1]
    TorClient(socks_port=proxy.port, impersonate="chrome").request(
        f"http://127.0.0.1:{port}/", timeout=5
    )
    watcher.join(2)
    direct.close()
    assert reached == []
    assert proxy.connects[0]["port"] == port  # it went to Tor instead


def test_pool_lanes_keep_their_socks_credentials(fake_socks):
    proxy = fake_socks()
    client = TorClient(socks_port=proxy.port, impersonate="firefox")
    with client.circuit_pool(2).build() as pool:
        for lane in pool.circuits:
            lane.session.get("http://target.invalid/", timeout=5)
    users = [c["username"] for c in proxy.connects]
    assert [user.split("-")[0] for user in users] == ["tsm1", "tsm2"]
    assert all(c["atyp"] == DOMAIN for c in proxy.connects)


def test_httpx_spelling_of_common_options_is_accepted(fake_socks, http_response):
    proxy = fake_socks(_redirecting(http_response))
    client = TorClient(socks_port=proxy.port, impersonate="chrome")
    response = client.request(
        "http://target.invalid/start", follow_redirects=False, timeout=5
    )
    assert response.status_code == 302
    client.request("http://target.invalid/post", method="POST", content=b"payload")
    assert proxy.requests[-1]["body"] == b"payload"


def test_async_impersonation_routes_through_tor(
    hostile_environment, fake_socks, http_response
):
    proxy = fake_socks(_redirecting(http_response))

    async def run():
        client = TorClientAsync(socks_port=proxy.port, impersonate="chrome")
        client._session = client._new_session()
        try:
            return await client.request("http://target.invalid/start", timeout=5)
        finally:
            await client.__aexit__(None, None, None)
            assert client._session is None

    assert asyncio.run(run()).status_code == 200
    assert [(c["host"], c["atyp"]) for c in proxy.connects] == [
        ("target.invalid", DOMAIN),
        ("redirect.invalid", DOMAIN),
    ]


def test_impersonate_conflicts_with_header_rotation():
    with pytest.raises(ValueError, match="conflict"):
        TorClient(impersonate="chrome", rotate_headers=True)


def test_impersonate_rejects_an_ssl_context():
    with pytest.raises(ValueError, match="CA bundle"):
        make_client("socks5h://127.0.0.1:9050", ssl.create_default_context(), "chrome")


def test_missing_extra_gives_an_install_hint(monkeypatch):
    monkeypatch.setitem(sys.modules, "curl_cffi", None)
    with pytest.raises(ImportError, match=r"\[impersonate\]"):
        TorClient(impersonate="chrome")._create_session()
