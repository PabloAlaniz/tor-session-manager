import asyncio
from types import SimpleNamespace

import httpx
import pytest

from tor_session_manager import quality
from tor_session_manager.aio import AsyncResponse, TorClientAsync
from tor_session_manager.exceptions import (
    AllIPCheckersFailedError,
    BlockedResponseError,
    ControlAuthError,
    TorConnectionError,
    TorNotReadyError,
    TorSessionError,
)


def _client(handler):
    """A TorClientAsync whose HTTP client answers from ``handler(request)``."""
    client = TorClientAsync()
    client._session = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return client


def _clock(monkeypatch, *ticks):
    seq = iter(ticks)
    monkeypatch.setattr(
        quality, "time", SimpleNamespace(perf_counter=lambda: next(seq))
    )


# --- get_ip ------------------------------------------------------------------


def test_get_ip_first_checker_ok():
    client = _client(lambda request: httpx.Response(200, json={"ip": "1.2.3.4"}))
    assert asyncio.run(client.get_ip()) == "1.2.3.4"


def test_get_ip_falls_back_to_second():
    def handler(request):
        if "ipify" in str(request.url):
            raise httpx.ConnectError("down")
        return httpx.Response(200, text="5.6.7.8\n")

    assert asyncio.run(_client(handler).get_ip()) == "5.6.7.8"


def test_get_ip_all_fail_raises():
    def handler(request):
        raise httpx.ConnectError("no net")

    with pytest.raises(AllIPCheckersFailedError):
        asyncio.run(_client(handler).get_ip())


# --- request -----------------------------------------------------------------


def test_request_returns_an_httpx_response():
    def handler(request):
        assert request.method == "POST"
        assert request.content == b'{"a":1}'
        return httpx.Response(201, headers={"X": "y"}, content=b"hello")

    resp = asyncio.run(
        _client(handler).request("http://x", method="POST", json={"a": 1})
    )
    assert isinstance(resp, AsyncResponse) and AsyncResponse is httpx.Response
    assert resp.status_code == 201
    assert resp.headers["x"] == "y"
    assert resp.text == "hello"
    assert resp.content == b"hello"


def test_require_session_without_context_raises():
    with pytest.raises(RuntimeError):
        asyncio.run(TorClientAsync().get_ip())


# --- request_with_retry ------------------------------------------------------


def test_request_with_retry_rotates_until_clean(monkeypatch):
    responses = iter([httpx.Response(403), httpx.Response(200, text="ok")])
    client = _client(lambda request: next(responses))
    rotations = {"n": 0}

    async def _rotate():
        rotations["n"] += 1

    monkeypatch.setattr(client, "rotate", _rotate)
    resp = asyncio.run(client.request_with_retry("http://x", max_rotations=3))
    assert resp.status_code == 200
    assert rotations["n"] == 1


def test_request_with_retry_raises_when_always_blocked(monkeypatch):
    client = _client(lambda request: httpx.Response(403))

    async def _rotate():
        pass

    monkeypatch.setattr(client, "rotate", _rotate)
    with pytest.raises(BlockedResponseError) as exc:
        asyncio.run(client.request_with_retry("http://x", max_rotations=2))
    assert exc.value.reason == "http_403"


# --- measurements ------------------------------------------------------------


def test_measure_latency_median(monkeypatch):
    _clock(monkeypatch, 0.0, 0.010, 1.0, 1.030, 2.0, 2.020)
    client = _client(lambda request: httpx.Response(200))
    assert asyncio.run(client.measure_latency(samples=3)) == pytest.approx(20.0)


def test_measure_latency_rejects_zero_samples():
    client = _client(lambda request: httpx.Response(200))
    with pytest.raises(ValueError):
        asyncio.run(client.measure_latency(samples=0))


def test_measure_throughput_kbps(monkeypatch):
    _clock(monkeypatch, 0.0, 0.1)
    client = _client(lambda request: httpx.Response(200, content=b"x" * 102400))
    assert asyncio.run(client.measure_throughput()) == pytest.approx(1000.0)


def test_benchmark_combines(monkeypatch):
    _clock(monkeypatch, 0.0, 0.05, 1.0, 1.1)  # latency sample, then throughput
    client = _client(lambda request: httpx.Response(200, content=b"x" * 102400))
    health = asyncio.run(client.benchmark(samples=1))
    assert health.latency_ms == pytest.approx(50.0)
    assert health.throughput_kbps is not None
    assert health.ok is True


def test_benchmark_tolerates_failures():
    def handler(request):
        raise httpx.ConnectError("down")

    health = asyncio.run(_client(handler).benchmark(samples=1))
    assert health.ok is False and health.measured_at is not None


# --- control plane (against the fake control port) ---------------------------


def test_control_operations_use_the_async_controller(fake_tor):
    tor = fake_tor(methods=["SAFECOOKIE"])
    client = TorClientAsync(control_port=tor.port, rotate_delay=0)

    async def scenario():
        assert await client.is_ready() is True
        await client.rotate()
        await client.set_exit_country("DE", strict=False)
        await client.reset_exit_nodes()

    asyncio.run(scenario())
    assert "SIGNAL NEWNYM" in tor.commands
    assert 'SETCONF ExitNodes="{de}"' in tor.commands
    assert 'SETCONF StrictNodes="0"' in tor.commands
    assert "RESETCONF ExitNodes StrictNodes" in tor.commands


def test_control_failures(fake_tor):
    tor = fake_tor(methods=["HASHEDPASSWORD"], password="right")
    client = TorClientAsync(control_port=tor.port, password="wrong")
    with pytest.raises(ControlAuthError):
        asyncio.run(client.is_ready())
    with pytest.raises(ControlAuthError):
        asyncio.run(client.__aenter__())
    with pytest.raises(TorConnectionError):
        asyncio.run(client.rotate())


def test_unexpected_controller_errors_are_wrapped(monkeypatch):
    import tor_session_manager.aio as aio_mod

    async def boom(*args, **kwargs):
        raise RuntimeError("weird")

    monkeypatch.setattr(aio_mod, "open_async_controller", boom)
    with pytest.raises(TorConnectionError, match="weird"):
        asyncio.run(TorClientAsync().rotate())


def test_new_circuit_verify_returns_ip(monkeypatch):
    client = _client(lambda request: httpx.Response(200))
    seen = {}

    async def _set(**kw):
        seen["set"] = kw

    async def _rotate():
        seen["rotated"] = True

    async def _get_ip():
        return "7.7.7.7"

    monkeypatch.setattr(client, "set_exit_nodes", _set)
    monkeypatch.setattr(client, "rotate", _rotate)
    monkeypatch.setattr(client, "get_ip", _get_ip)

    assert asyncio.run(client.new_circuit(exit_country="nl")) == "7.7.7.7"
    assert seen["rotated"] is True
    assert seen["set"]["countries"] == ["nl"]
    assert asyncio.run(client.new_circuit(verify=False)) is None


def test_new_circuit_verify_failure_raises(monkeypatch):
    client = _client(lambda request: httpx.Response(200))

    async def _rotate():
        pass

    async def _get_ip():
        raise AllIPCheckersFailedError("no route")

    monkeypatch.setattr(client, "rotate", _rotate)
    monkeypatch.setattr(client, "get_ip", _get_ip)
    with pytest.raises(TorSessionError):
        asyncio.run(client.new_circuit(exit_country="zz"))


def test_async_context_manager_lifecycle(monkeypatch):
    client = TorClientAsync()

    async def ready():
        return True

    monkeypatch.setattr(client, "is_ready", ready)

    async def _run():
        async with client as c:
            assert c._session is not None
        assert client._session is None

    asyncio.run(_run())


def test_async_context_manager_not_ready(monkeypatch):
    client = TorClientAsync()

    async def not_ready():
        return False

    monkeypatch.setattr(client, "is_ready", not_ready)

    async def _run():
        async with client:
            pass

    with pytest.raises(TorNotReadyError):
        asyncio.run(_run())


# --- gather_requests ---------------------------------------------------------


def test_gather_requests_concurrent_and_tolerant():
    def handler(request):
        if request.url.host == "bad":
            raise httpx.ConnectError("boom")
        return httpx.Response(200, text=str(request.url))

    client = _client(handler)
    results = asyncio.run(
        client.gather_requests(["http://a/", "http://bad/", "http://b/"])
    )
    assert results[0].text == "http://a/"
    assert results[1] is None  # failed URL -> None, positions aligned
    assert results[2].text == "http://b/"


def test_gather_requests_respects_semaphore():
    active = {"now": 0, "peak": 0}

    async def handler(request):
        active["now"] += 1
        active["peak"] = max(active["peak"], active["now"])
        await asyncio.sleep(0.01)
        active["now"] -= 1
        return httpx.Response(200)

    client = _client(handler)
    client.max_concurrency = 2
    results = asyncio.run(client.gather_requests([f"http://{i}/" for i in range(6)]))
    assert len(results) == 6 and all(r is not None for r in results)
    assert active["peak"] <= 2
