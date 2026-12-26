"""Where Tor listens, which circuit is in use, and exit pins that clean up."""

import asyncio
import os
import socket
import tempfile
import threading

import pytest

from tor_session_manager import diagnostics, fingerprint
from tor_session_manager.aio import TorClientAsync
from tor_session_manager.client import TorClient
from tor_session_manager.control import AsyncController, Controller
from tor_session_manager.control import _protocol as proto
from tor_session_manager.exceptions import ControlSocketError
from tor_session_manager.fingerprint import (
    BROWSER_PROFILES,
    HeaderRotator,
    chrome_brands,
    decodable_encodings,
)
from tor_session_manager.pool import CircuitPool
from tor_session_manager.transport import proxy_url

FP_A = "A" * 40
unix_only = pytest.mark.skipif(
    not hasattr(socket, "AF_UNIX") or os.name == "nt", reason="needs Unix sockets"
)


# -- where Tor listens ------------------------------------------------------------


def test_proxy_url_host():
    assert proxy_url(9050) == "socks5h://127.0.0.1:9050"
    assert proxy_url(9050, host="tor.internal") == "socks5h://tor.internal:9050"
    assert proxy_url(9050, host="::1") == "socks5h://[::1]:9050"
    assert proxy_url(9050, "u", "p", host="[::1]") == "socks5h://u:p@[::1]:9050"


def test_clients_and_pool_use_the_socks_host(monkeypatch):
    client = TorClient(socks_host="10.0.0.5", socks_port=9150)
    assert client.proxy_url == "socks5h://10.0.0.5:9150"
    assert TorClientAsync(socks_host="10.0.0.5").proxy_url == (
        "socks5h://10.0.0.5:9050"
    )
    pool = CircuitPool(client, size=1).build()
    try:
        assert pool.circuits[0].proxy_url.endswith("@10.0.0.5:9150")
    finally:
        pool.close()


def test_control_host_is_used(fake_tor):
    tor = fake_tor()
    assert TorClient(control_host="localhost", control_port=tor.port).is_ready()

    async def ready():
        client = TorClientAsync(control_host="localhost", control_port=tor.port)
        return await client.is_ready()

    assert asyncio.run(ready())


@pytest.fixture
def unix_tor(fake_tor):
    """A control Unix socket that relays to a fake Tor's TCP control port."""
    tor = fake_tor()
    # Short path: Unix socket paths are limited to about 100 bytes.
    directory = tempfile.mkdtemp(prefix="tsm")
    path = os.path.join(directory, "control")
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(path)
    server.listen(4)

    def pipe(source, target):
        try:
            while data := source.recv(4096):
                target.sendall(data)
        except OSError:
            pass
        finally:
            for end in (source, target):
                try:
                    end.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    def serve():
        while True:
            try:
                conn, _ = server.accept()
            except OSError:
                return
            upstream = socket.create_connection(("127.0.0.1", tor.port))
            threading.Thread(target=pipe, args=(conn, upstream), daemon=True).start()
            threading.Thread(target=pipe, args=(upstream, conn), daemon=True).start()

    threading.Thread(target=serve, daemon=True).start()
    yield tor, path
    server.close()
    os.unlink(path)
    os.rmdir(directory)


@unix_only
def test_control_over_a_unix_socket(unix_tor):
    tor, path = unix_tor
    # A port nothing listens on: only the socket can have answered.
    client = TorClient(control_socket=path, control_port=1, rotate_delay=0)
    assert client.is_ready()
    client.rotate()
    assert "SIGNAL NEWNYM" in tor.commands

    async def scenario():
        client = TorClientAsync(control_socket=path, control_port=1)
        return await client.is_ready()

    assert asyncio.run(scenario())

    checks = {}
    diagnostics._check_controller(client, checks)
    assert checks["authentication"]["status"] == "ok"


@unix_only
def test_missing_unix_socket_is_a_control_socket_error(tmp_path):
    missing = str(tmp_path / "nope")
    with pytest.raises(ControlSocketError, match="control socket"):
        Controller.from_socket(missing)
    with pytest.raises(ControlSocketError, match="control socket"):
        asyncio.run(AsyncController.from_socket(missing))
    assert TorClient(control_socket=missing).is_ready() is False


# -- GETCONF and streams -------------------------------------------------------------


def _drive(flow, *replies):
    """Run a protocol flow against canned reply lines; return (commands, result)."""
    commands = [next(flow)]
    for raw in replies:
        parser = proto.ReplyParser()
        reply = None
        for line in raw.split("\n"):
            reply = parser.feed(line)
        try:
            commands.append(flow.send(reply))
        except StopIteration as done:
            return commands, done.value
    raise AssertionError("flow wanted more replies")


def test_get_conf_values():
    commands, values = _drive(proto.get_conf("ExitNodes"), "250 ExitNodes={us},{de}")
    assert commands == ["GETCONF ExitNodes"] and values == ["{us},{de}"]
    # At its default, Tor answers with the bare keyword or an empty value.
    assert _drive(proto.get_conf("ExitNodes"), "250 ExitNodes")[1] == []
    assert _drive(proto.get_conf("ExitNodes"), "250 ExitNodes=")[1] == []
    many = _drive(proto.get_conf("Bridge"), '250-Bridge="a b"\n250 Bridge=c')[1]
    assert many == ["a b", "c"]


def test_get_streams():
    _, streams = _drive(
        proto.get_streams(),
        "250+stream-status=\n"
        "41 SUCCEEDED 7 example.com:443\n42 SENTCONNECT 9 a.com:80\n.\n250 OK",
    )
    assert [(s.id, s.status, s.circ_id, s.target) for s in streams] == [
        ("41", "SUCCEEDED", "7", "example.com:443"),
        ("42", "SENTCONNECT", "9", "a.com:80"),
    ]
    assert _drive(proto.get_streams(), "250-stream-status=\n250 OK")[1] == []
    with pytest.raises(ControlSocketError, match="Malformed stream-status"):
        _drive(proto.get_streams(), "250-stream-status=41 SUCCEEDED\n250 OK")


# -- which circuit is in use ---------------------------------------------------------


def _two_circuits(tor):
    tor.info["circuit-status"] = (
        f"7 BUILT ${FP_A}~old PURPOSE=GENERAL TIME_CREATED=2026-12-20T10:00:00\n"
        f"9 BUILT ${FP_A}~new PURPOSE=GENERAL TIME_CREATED=2026-12-20T11:00:00"
    )


def test_active_circuit_is_the_one_carrying_the_newest_stream(fake_tor):
    tor = fake_tor()
    _two_circuits(tor)
    client = TorClient(control_port=tor.port)
    aclient = TorClientAsync(control_port=tor.port)

    # No stream information: the newest general-purpose circuit is the guess.
    assert client.get_circuit_info().id == "9"

    tor.info["stream-status"] = (
        "3 SUCCEEDED 9 old.example:443\n"
        "5 SUCCEEDED 7 example.com:443\n"
        "6 SENTCONNECT 9 pending.example:443\n"
        "8 SUCCEEDED 0 detached.example:443"
    )
    assert client.get_circuit_info().id == "7"
    assert asyncio.run(aclient.get_circuit_info()).id == "7"
    # An explicit id is never overridden.
    assert client.get_circuit_info("9").id == "9"

    # A stream on a circuit that is gone falls back to the guess.
    tor.info["stream-status"] = "5 SUCCEEDED 99 example.com:443"
    assert client.get_circuit_info().id == "9"


# -- exit pins put back what was there -----------------------------------------------


def test_pinned_exit_restores_the_previous_constraint(fake_tor):
    tor = fake_tor()
    tor.conf = {"ExitNodes": ["{us}"], "StrictNodes": ["1"]}
    client = TorClient(control_port=tor.port, rotate_delay=0)
    with client.pinned_exit(countries=["de"], strict=False):
        assert tor.conf == {"ExitNodes": ["{de}"], "StrictNodes": ["0"]}
    assert tor.conf == {"ExitNodes": ["{us}"], "StrictNodes": ["1"]}
    assert tor.commands[-1] == 'SETCONF ExitNodes="{us}" StrictNodes="1"'


def test_async_pinned_exit_restores_the_previous_constraint(fake_tor):
    tor = fake_tor()
    tor.conf = {"ExitNodes": ["{us}"], "StrictNodes": ["1"]}

    async def scenario():
        client = TorClientAsync(control_port=tor.port, rotate_delay=0)
        async with client.pinned_exit(countries=["de"]):
            assert tor.conf["ExitNodes"] == ["{de}"]

    asyncio.run(scenario())
    assert tor.conf == {"ExitNodes": ["{us}"], "StrictNodes": ["1"]}


def test_pinned_exit_clears_the_pin_when_there_was_none(fake_tor):
    tor = fake_tor()
    client = TorClient(control_port=tor.port, rotate_delay=0)
    with pytest.raises(RuntimeError), client.pinned_exit(countries=["de"]):
        raise RuntimeError("boom")
    assert tor.conf == {}


# -- browser profiles ----------------------------------------------------------------


def test_chrome_brands_follow_chromium():
    # Values real Chrome releases send.
    assert chrome_brands(131) == (
        '"Google Chrome";v="131", "Chromium";v="131", "Not_A Brand";v="24"'
    )
    assert '"Not.A/Brand";v="24"' in chrome_brands(125)


def test_profiles_are_coherent_with_their_versions():
    chrome = BROWSER_PROFILES[0].headers
    version = str(fingerprint.CHROME_VERSION)
    assert f"Chrome/{version}." in chrome["User-Agent"]
    assert chrome["sec-ch-ua"] == chrome_brands(fingerprint.CHROME_VERSION)
    firefox = BROWSER_PROFILES[1].headers
    assert f"Firefox/{fingerprint.FIREFOX_VERSION}.0" in firefox["User-Agent"]
    assert "sec-ch-ua" not in firefox


def test_only_decodable_encodings_are_advertised(monkeypatch):
    installed = set()
    monkeypatch.setattr(
        fingerprint.importlib.util,
        "find_spec",
        lambda name: object() if name in installed else None,
    )
    assert decodable_encodings("gzip, deflate, br, zstd") == "gzip, deflate"
    assert HeaderRotator().next()["Accept-Encoding"] == "gzip, deflate"
    installed.update({"brotlicffi", "zstandard"})
    assert decodable_encodings("gzip, deflate, br, zstd") == "gzip, deflate, br, zstd"
    # The profile itself is never modified.
    assert BROWSER_PROFILES[0].headers["Accept-Encoding"] == "gzip, deflate, br, zstd"
