"""
Offline routing regression tests: never contact Tor or external endpoints.

Traffic goes to a local fake SOCKS5 proxy (see ``conftest.FakeSocks``) that
records each tunnel, so these tests check what actually leaves the client: every
request, redirects included, goes through the proxy, the destination hostname
is sent to the proxy (SOCKS address type 3) instead of being resolved locally,
and nothing in the environment can change that.
"""

import asyncio
import socket

import httpx
import pytest

from tor_session_manager.aio import TorClientAsync
from tor_session_manager.client import TorClient
from tor_session_manager.exceptions import AllIPCheckersFailedError

DOMAIN = 3  # SOCKS5 ATYP: the proxy resolves the name


@pytest.fixture(autouse=True)
def no_external_dns(monkeypatch):
    original = socket.getaddrinfo

    def local_only(host, *args, **kwargs):
        assert host == "127.0.0.1", f"Unexpected local DNS lookup: {host}"
        return original(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", local_only)


@pytest.fixture(params=["", "*", "target.invalid"])
def hostile_environment(monkeypatch, request, tmp_path):
    for name in (
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "http_proxy",
        "https_proxy",
        "all_proxy",
    ):
        monkeypatch.setenv(name, "http://environment-proxy.invalid:8080")
    monkeypatch.setenv("NO_PROXY", request.param)
    monkeypatch.setenv("no_proxy", request.param)
    netrc = tmp_path / ".netrc"
    netrc.write_text("machine target.invalid login leaked password secret\n")
    netrc.chmod(0o600)
    monkeypatch.setenv("NETRC", str(netrc))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "missing-ca.pem"))
    monkeypatch.setenv("SSL_CERT_DIR", str(tmp_path / "missing-ca-dir"))


def _redirecting(http_response):
    def respond(host, path):
        if path == "/start":
            return http_response(
                302, headers={"Location": "http://redirect.invalid/end"}
            )
        return http_response(200, b"done")

    return respond


def _refuse_all_connections(monkeypatch):
    connections = []

    def refused(sock, address):
        connections.append(address)
        raise ConnectionRefusedError("offline SOCKS proxy")

    monkeypatch.setattr(socket.socket, "connect", refused)
    return connections


@pytest.mark.parametrize("lane", [False, True])
def test_sync_traffic_and_redirects_use_tor_with_remote_dns(
    hostile_environment, fake_socks, http_response, lane
):
    proxy = fake_socks(_redirecting(http_response))
    client = TorClient(socks_port=proxy.port)
    session = (
        client.circuit_pool(1)._new_lane().session if lane else client._create_session()
    )
    with session:
        response = session.get("http://target.invalid/start")
    assert response.status_code == 200 and response.text == "done"
    assert [(c["host"], c["atyp"]) for c in proxy.connects] == [
        ("target.invalid", DOMAIN),
        ("redirect.invalid", DOMAIN),
    ]
    assert all("authorization" not in r["headers"] for r in proxy.requests)


def test_https_tunnel_sends_the_hostname_to_tor(hostile_environment, fake_socks):
    proxy = fake_socks()
    with pytest.raises(httpx.TransportError):
        TorClient(socks_port=proxy.port).request("https://target.invalid/", timeout=5)
    assert proxy.connects == [
        {
            "atyp": DOMAIN,
            "host": "target.invalid",
            "port": 443,
            "username": None,
            "password": None,
        }
    ]


def test_request_helpers_use_the_same_route(fake_socks, http_response):
    proxy = fake_socks(lambda host, path: http_response(200, b'{"ip": "203.0.113.5"}'))
    client = TorClient(socks_port=proxy.port)
    assert client.request("http://target.invalid/x").status_code == 200
    assert proxy.connects[-1]["host"] == "target.invalid"


def test_pool_lanes_are_isolated_by_socks_credentials(fake_socks):
    proxy = fake_socks()
    pool = TorClient(socks_port=proxy.port).circuit_pool(2).build()
    with pool:
        for lane in pool.circuits:
            lane.session.get("http://target.invalid/")
    assert [(c["username"], c["password"]) for c in proxy.connects] == [
        ("tsm1", "tsm1"),
        ("tsm2", "tsm2"),
    ]


@pytest.mark.parametrize("scheme", ["http", "https"])
def test_unavailable_tor_never_connects_to_target_or_env_proxy(
    monkeypatch, hostile_environment, scheme
):
    connections = _refuse_all_connections(monkeypatch)
    with pytest.raises(httpx.TransportError):
        TorClient(socks_port=19050).request(f"{scheme}://target.invalid/", timeout=0.1)
    assert connections
    assert all(address == ("127.0.0.1", 19050) for address in connections)


def test_ip_checker_fallback_never_falls_back_to_direct(
    monkeypatch, hostile_environment
):
    connections = _refuse_all_connections(monkeypatch)
    with pytest.raises(AllIPCheckersFailedError):
        TorClient(socks_port=19050).get_ip()
    assert len(connections) >= 2
    assert all(address == ("127.0.0.1", 19050) for address in connections)


def test_pool_unavailable_tor_never_connects_direct(monkeypatch, hostile_environment):
    connections = _refuse_all_connections(monkeypatch)
    with TorClient(socks_port=19050).circuit_pool(1)._new_lane().session as session:
        with pytest.raises(httpx.TransportError):
            session.get("https://target.invalid", timeout=0.1)
    assert connections
    assert all(address == ("127.0.0.1", 19050) for address in connections)


@pytest.mark.parametrize("key", ["proxies", "proxy", "mounts", "transport"])
def test_per_request_proxy_overrides_rejected(key):
    with pytest.raises(ValueError, match="proxy overrides"):
        TorClient().request("https://target.invalid", **{key: None})


# -- async --------------------------------------------------------------------


def test_async_traffic_and_redirects_use_tor_with_remote_dns(
    hostile_environment, fake_socks, http_response
):
    proxy = fake_socks(_redirecting(http_response))

    async def run():
        client = TorClientAsync(socks_port=proxy.port)
        client._session = client._new_session()
        try:
            return await client.request("http://target.invalid/start")
        finally:
            await client._session.aclose()

    response = asyncio.run(run())
    assert response.status_code == 200
    assert [(c["host"], c["atyp"]) for c in proxy.connects] == [
        ("target.invalid", DOMAIN),
        ("redirect.invalid", DOMAIN),
    ]
    assert all("authorization" not in r["headers"] for r in proxy.requests)


@pytest.mark.parametrize("key", ["proxy", "mounts", "transport"])
def test_async_proxy_overrides_rejected(key):
    with pytest.raises(ValueError, match="proxy overrides"):
        asyncio.run(TorClientAsync().request("https://target.invalid", **{key: None}))


def test_async_unavailable_tor_never_connects_direct(monkeypatch, hostile_environment):
    connections = _refuse_all_connections(monkeypatch)

    async def run():
        client = TorClientAsync(socks_port=19050)
        client._session = client._new_session()
        try:
            with pytest.raises(httpx.TransportError):
                await client.request("https://target.invalid", timeout=0.1)
        finally:
            await client._session.aclose()

    asyncio.run(run())
    assert connections
    assert all(address == ("127.0.0.1", 19050) for address in connections)


def test_custom_ca_is_explicit_and_reaches_every_client(monkeypatch):
    seen = []
    real = httpx.Client

    def spy(**kwargs):
        seen.append(kwargs["verify"])
        return real(**kwargs)

    monkeypatch.setattr(httpx, "Client", spy)
    client = TorClient(verify=False)
    client._create_session().close()
    client.circuit_pool(1)._new_lane().session.close()
    assert seen == [False, False]
    assert TorClientAsync(verify=False)._new_session() is not None
