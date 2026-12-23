"""Rotation end to end: control port and SOCKS proxy are local fakes."""

import asyncio
import threading
import time

import pytest

from tor_session_manager import TorClient, TorClientAsync
from tor_session_manager.exceptions import BlockedResponseError

URL = "http://target.invalid/"


def _client(fake_tor, fake_socks, respond=None, **kwargs):
    tor, socks = fake_tor(), fake_socks(respond)
    kwargs.setdefault("rotate_delay", 0)
    return tor, socks, dict(control_port=tor.port, socks_port=socks.port, **kwargs)


@pytest.fixture
def no_newnym_interval(monkeypatch):
    monkeypatch.setattr(TorClient, "NEWNYM_INTERVAL", 0)
    monkeypatch.setattr(TorClientAsync, "NEWNYM_INTERVAL", 0)


# -- sync ------------------------------------------------------------------------


def test_requests_share_a_connection_until_rotation(fake_tor, fake_socks):
    _, socks, options = _client(fake_tor, fake_socks)
    with TorClient(**options) as client:
        client.request(URL)
        client.request(URL)
        assert len(socks.connects) == 1
        client.rotate()
        client.request(URL)
    assert len(socks.connects) == 2


def test_rotation_drops_cookies(fake_tor, fake_socks, http_response):
    respond = lambda host, path: http_response(  # noqa: E731
        200, b"ok", {"Set-Cookie": "track=abc123; Path=/"}
    )
    _, socks, options = _client(fake_tor, fake_socks, respond)
    with TorClient(**options) as client:
        client.request(URL)
        client.request(URL)
        client.rotate()
        client.request(URL)
    cookies = [request["headers"].get("cookie") for request in socks.requests]
    assert cookies == [None, "track=abc123", None]


def test_retry_on_block_uses_a_new_connection_each_time(
    fake_tor, fake_socks, http_response, no_newnym_interval
):
    respond = lambda host, path: http_response(403, b"denied")  # noqa: E731
    tor, socks, options = _client(fake_tor, fake_socks, respond)
    with TorClient(**options) as client:
        with pytest.raises(BlockedResponseError):
            client.request_with_retry(URL, max_rotations=2)
    assert len(socks.connects) == 3
    assert tor.commands.count("SIGNAL NEWNYM") == 2


def test_rotation_without_context_manager_keeps_no_session(fake_tor, fake_socks):
    _, socks, options = _client(fake_tor, fake_socks)
    client = TorClient(**options)
    client.rotate()
    assert client._session is None
    client.request(URL)
    assert len(socks.connects) == 1


def test_rotation_with_impersonate_opens_a_new_connection(fake_tor, fake_socks):
    pytest.importorskip("curl_cffi")
    _, socks, options = _client(fake_tor, fake_socks, impersonate="chrome")
    with TorClient(**options) as client:
        client.request(URL)
        client.rotate()
        client.request(URL)
    assert len(socks.connects) == 2


def test_rotations_respect_the_newnym_interval(fake_tor, fake_socks, monkeypatch):
    clock = {"now": 100.0}
    sleeps = []

    def sleep(seconds):
        sleeps.append(seconds)
        clock["now"] += seconds

    monkeypatch.setattr(time, "monotonic", lambda: clock["now"])
    monkeypatch.setattr(time, "sleep", sleep)
    tor, _, options = _client(fake_tor, fake_socks, rotate_delay=2)
    client = TorClient(**options)

    client.rotate()  # first one goes out at once
    assert sleeps == [2]
    client.rotate()  # 2s after the previous signal: 8s short of the interval
    assert sleeps == [2, 8, 2]
    clock["now"] += 30
    client.rotate()  # long after: no extra wait
    assert sleeps == [2, 8, 2, 2]
    assert tor.commands.count("SIGNAL NEWNYM") == 3


# -- async -----------------------------------------------------------------------


def test_async_rotation_opens_a_new_connection_without_cookies(
    fake_tor, fake_socks, http_response
):
    respond = lambda host, path: http_response(  # noqa: E731
        200, b"ok", {"Set-Cookie": "track=abc123; Path=/"}
    )
    _, socks, options = _client(fake_tor, fake_socks, respond)

    async def scenario():
        async with TorClientAsync(**options) as client:
            await client.request(URL)
            await client.request(URL)
            await client.rotate()
            await client.request(URL)

    asyncio.run(scenario())
    assert len(socks.connects) == 2
    cookies = [request["headers"].get("cookie") for request in socks.requests]
    assert cookies == [None, "track=abc123", None]


def test_async_retry_on_block_uses_a_new_connection_each_time(
    fake_tor, fake_socks, http_response, no_newnym_interval
):
    respond = lambda host, path: http_response(403, b"denied")  # noqa: E731
    _, socks, options = _client(fake_tor, fake_socks, respond)

    async def scenario():
        async with TorClientAsync(**options) as client:
            await client.request_with_retry(URL, max_rotations=2)

    with pytest.raises(BlockedResponseError):
        asyncio.run(scenario())
    assert len(socks.connects) == 3


def test_async_rotation_lets_requests_in_flight_finish(
    fake_tor, fake_socks, http_response
):
    release = threading.Event()

    def respond(host, path):
        if path == "/slow":
            release.wait(10)
        return http_response(200, path.encode())

    _, socks, options = _client(fake_tor, fake_socks, respond)

    async def scenario():
        async with TorClientAsync(**options) as client:
            slow = asyncio.create_task(client.request(URL + "slow"))
            while not socks.requests:
                await asyncio.sleep(0.01)
            old_session = client._session
            await client.rotate()
            assert client._session is not old_session
            assert not old_session.is_closed  # still serving the slow request
            fast = await client.request(URL + "fast")
            release.set()
            response = await slow
            assert old_session.is_closed  # closed once its last request ended
            return response.text, fast.text

    try:
        assert asyncio.run(scenario()) == ("/slow", "/fast")
    finally:
        release.set()
    assert len(socks.connects) == 2


def test_async_exit_closes_sessions_still_in_flight(fake_tor, fake_socks):
    _, _, options = _client(fake_tor, fake_socks)

    async def scenario():
        async with TorClientAsync(**options) as client:
            async with client._borrow_session() as borrowed:
                await client.rotate()
                assert not borrowed.is_closed
                await client.__aexit__(None, None, None)
                assert borrowed.is_closed
        assert client._retired == {} and client._in_flight == {}

    asyncio.run(scenario())


def test_async_rotations_respect_the_newnym_interval(fake_tor, fake_socks, monkeypatch):
    clock = {"now": 100.0}
    sleeps = []

    async def sleep(seconds):
        sleeps.append(seconds)
        clock["now"] += seconds

    monkeypatch.setattr(time, "monotonic", lambda: clock["now"])
    monkeypatch.setattr(asyncio, "sleep", sleep)
    _, _, options = _client(fake_tor, fake_socks, rotate_delay=2)
    client = TorClientAsync(**options)

    async def scenario():
        await client.rotate()
        await client.rotate()

    asyncio.run(scenario())
    assert sleeps == [2, 8, 2]
