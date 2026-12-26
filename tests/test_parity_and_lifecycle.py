"""The async client mirrors the sync one; clients, pools and Tor clean up."""

import asyncio
import base64
import os
import stat
import sys
import textwrap
import threading
import time

import httpx
import pytest

from tor_session_manager import pool as pool_mod
from tor_session_manager.aio import TorClientAsync
from tor_session_manager.client import TorClient
from tor_session_manager.control import launch_tor
from tor_session_manager.exceptions import TorLaunchError, TorSessionError
from tor_session_manager.pacing import RateLimiter
from tor_session_manager.pool import CircuitPool

FP_A = "A" * 40
FP_C = "C" * 40


def _async_client(handler, **options):
    client = TorClientAsync(**options)
    client._session = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return client


# -- async parity -----------------------------------------------------------------


def test_async_circuit_introspection(fake_tor):
    tor = fake_tor()
    identity = base64.b64encode(bytes.fromhex(FP_C)).decode().rstrip("=")
    tor.info["circuit-status"] = (
        f"1 BUILT ${FP_A}~g,${FP_C}~x PURPOSE=GENERAL "
        "TIME_CREATED=2026-12-20T10:00:00.000000\n"
        f"2 BUILT ${FP_A}~g PURPOSE=HS_CLIENT_INTRO"
    )
    tor.info[f"ns/id/{FP_C}"] = f"r x {identity} d 2026-12-20 10:00:00 192.0.2.9 443 0"
    tor.info["ip-to-country/192.0.2.9"] = "de"
    client = TorClientAsync(control_port=tor.port)

    async def scenario():
        circuits = await client.list_circuits()
        active = await client.get_circuit_info()
        country = await client.get_exit_country()
        with pytest.raises(TorSessionError, match="not found"):
            await client.get_circuit_info("99")
        return circuits, active, country

    circuits, active, country = asyncio.run(scenario())
    assert [c.id for c in circuits] == ["1", "2"]
    assert active.id == "1"
    assert active.exit_relay.address == "192.0.2.9"
    assert country == "de"


def test_async_wait_for_new_ip(monkeypatch):
    client = TorClientAsync()
    ips = iter(["1.1.1.1", "1.1.1.1", "2.2.2.2"])
    rotations = []

    async def get_ip():
        return next(ips)

    async def rotate():
        rotations.append(1)

    monkeypatch.setattr(client, "get_ip", get_ip)
    monkeypatch.setattr(client, "rotate", rotate)
    assert asyncio.run(client.wait_for_new_ip()) == "2.2.2.2"
    assert len(rotations) == 2


def test_async_wait_for_new_ip_gives_up(monkeypatch):
    client = TorClientAsync()

    async def get_ip():
        return "1.1.1.1"

    async def rotate():
        pass

    monkeypatch.setattr(client, "get_ip", get_ip)
    monkeypatch.setattr(client, "rotate", rotate)
    with pytest.raises(TorSessionError, match="did not change after 2"):
        asyncio.run(client.wait_for_new_ip(max_attempts=2))


def test_async_pinned_exit_always_resets(fake_tor, monkeypatch):
    tor = fake_tor()
    client = TorClientAsync(control_port=tor.port, rotate_delay=0)

    async def scenario():
        with pytest.raises(RuntimeError, match="boom"):
            async with client.pinned_exit(countries=["de"]) as pinned:
                assert pinned is client
                raise RuntimeError("boom")

    asyncio.run(scenario())
    conf = [c for c in tor.commands if "CONF" in c or c.startswith("SIGNAL")]
    assert conf == [
        "GETCONF ExitNodes",
        "GETCONF StrictNodes",
        'SETCONF ExitNodes="{de}" StrictNodes="1"',
        "SIGNAL NEWNYM",
        "SETCONF ExitNodes StrictNodes",
    ]
    assert tor.conf == {}


def test_async_rotates_headers_and_paces(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request.headers["user-agent"])
        return httpx.Response(429)

    client = _async_client(handler, rotate_headers=True, rate_limit=1.0)
    sleeps = []

    async def fake_sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)

    async def scenario():
        await client.request("http://example.com/a")
        await client.request("http://example.com/b")

    asyncio.run(scenario())
    assert len(set(seen)) == 2
    # The first 429 doubled the interval the second request had to wait.
    assert len(sleeps) == 1 and 1.0 < sleeps[0] <= 2.0
    assert client._rate_limiter.interval_for("example.com") == pytest.approx(4.0)


def test_async_is_exit_blocklisted():
    client = _async_client(lambda request: httpx.Response(403))
    assert asyncio.run(client.is_exit_blocklisted("http://example.com")) == "http_403"


def test_gather_requests_can_return_the_exceptions():
    def handler(request):
        if request.url.path == "/bad":
            raise httpx.ConnectError("refused")
        return httpx.Response(200)

    urls = ["http://example.com/ok", "http://example.com/bad"]

    async def scenario():
        client = _async_client(handler)
        return (
            await client.gather_requests(urls),
            await client.gather_requests(urls, return_exceptions=True),
        )

    quiet, loud = asyncio.run(scenario())
    assert quiet[0].status_code == 200 and quiet[1] is None
    assert loud[0].status_code == 200
    assert isinstance(loud[1], httpx.ConnectError)


def test_both_clients_expose_the_same_public_methods():
    def names(cls):
        return {name for name in dir(cls) if not name.startswith("_")}

    sync_only = {"circuit_pool", "rotated_session", "close"}
    async_only = {"gather_requests", "aclose"}
    assert names(TorClient) - names(TorClientAsync) == sync_only
    assert names(TorClientAsync) - names(TorClient) == async_only


# -- closing ----------------------------------------------------------------------


def test_close_is_idempotent():
    class Session:
        closed = 0

        def close(self):
            self.closed += 1

    client = TorClient()
    session = client._session = Session()
    client.close()
    client.close()
    assert session.closed == 1 and client._session is None


def test_aclose_is_idempotent():
    client = _async_client(lambda request: httpx.Response(200))
    session = client._session

    async def scenario():
        await client.aclose()
        await client.aclose()

    asyncio.run(scenario())
    assert session.is_closed and client._session is None


# -- pacing -----------------------------------------------------------------------


def test_reserve_books_consecutive_slots_without_sleeping(monkeypatch):
    monkeypatch.setattr(time, "sleep", lambda s: pytest.fail("reserve must not sleep"))
    limiter = RateLimiter(min_interval=5.0)
    waits = [limiter.reserve("h") for _ in range(3)]
    assert waits[0] == 0
    assert waits[1] == pytest.approx(5.0, abs=0.1)
    assert waits[2] == pytest.approx(10.0, abs=0.1)
    assert limiter.reserve("other") == 0


# -- pool -------------------------------------------------------------------------


def test_pool_benchmarks_lanes_in_parallel(monkeypatch):
    class Session:
        def close(self):
            pass

    monkeypatch.setattr(pool_mod, "make_client", lambda proxy, **kw: Session())
    barrier = threading.Barrier(3, timeout=5)

    def latency(session, url, timeout, samples=3):
        # Passes only if the three lanes are being measured at the same time.
        barrier.wait()
        return 10.0

    monkeypatch.setattr(pool_mod, "measure_latency", latency)
    monkeypatch.setattr(pool_mod, "measure_throughput", lambda *a, **kw: 1.0)
    monkeypatch.setattr(pool_mod, "fetch_ip_with_fallback", lambda *a, **kw: "9.9.9.9")

    pool = CircuitPool(TorClient(), size=3).build().benchmark()
    assert [c.health.latency_ms for c in pool.circuits] == [10.0] * 3
    assert [c.exit_ip for c in pool.circuits] == ["9.9.9.9"] * 3
    assert CircuitPool(TorClient(), size=3).benchmark().circuits == []


# -- launching Tor ----------------------------------------------------------------


def _fake_tor_binary(tmp_path, body):
    script = tmp_path / "fake-tor"
    script.write_text(f"#!{sys.executable}\n" + textwrap.dedent(body))
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return str(script)


def _alive(pid):
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


@pytest.mark.skipif(os.name == "nt", reason="uses a shebang script")
def test_a_tor_that_does_not_bootstrap_is_not_left_running(tmp_path):
    pid_file = tmp_path / "pid"
    tor_cmd = _fake_tor_binary(
        tmp_path,
        f"""
        import os, time
        open({str(pid_file)!r}, "w").write(str(os.getpid()))
        print("[notice] Bootstrapped 10%", flush=True)
        time.sleep(30)
        """,
    )
    with pytest.raises(TorLaunchError, match="did not bootstrap"):
        launch_tor({}, tor_cmd=tor_cmd, timeout=1.5, take_ownership=False)
    # Killed and reaped: the pid no longer names a process of ours.
    assert not _alive(int(pid_file.read_text()))
