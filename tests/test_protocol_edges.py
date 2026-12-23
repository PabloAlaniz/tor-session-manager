"""Error paths of the control-port client, against the fake control port."""

import asyncio
import threading

import pytest

from tor_session_manager import TorClient, TorNotReadyError, pytest_plugin
from tor_session_manager.control import AsyncController, Controller
from tor_session_manager.control import _protocol as proto
from tor_session_manager.exceptions import ControlAuthError, ControlSocketError


def _connect(tor):
    controller = Controller.from_port(port=tor.port, timeout=5)
    controller.authenticate()
    return controller


# -- broken replies --------------------------------------------------------------


def test_decode_line_rejects_closed_and_truncated_input():
    with pytest.raises(ControlSocketError, match="closed"):
        proto.decode_line(b"")
    with pytest.raises(ControlSocketError, match="too long or truncated"):
        proto.decode_line(b"250 OK")


def test_connection_closed_in_the_middle_of_a_reply(fake_tor):
    tor = fake_tor()
    controller = _connect(tor)
    tor.raw_reply = b"250+circuit-status=\r\n1 BUILT\r\n"  # then the server hangs up
    with pytest.raises(ControlSocketError, match="closed"):
        controller.get_info("circuit-status")
    assert not controller.is_alive()
    with pytest.raises(ControlSocketError, match="is closed"):
        controller.signal("NEWNYM")


def test_a_line_over_the_limit_is_rejected(fake_tor):
    tor = fake_tor()
    controller = _connect(tor)
    tor.raw_reply = b"250-version=" + b"x" * (proto.MAX_LINE + 10) + b"\r\n250 OK\r\n"
    with pytest.raises(ControlSocketError, match="too long"):
        controller.get_info("version")
    assert not controller.is_alive()


def test_async_line_over_the_limit_is_rejected(fake_tor):
    tor = fake_tor()

    async def scenario():
        controller = await AsyncController.from_port(port=tor.port, timeout=5)
        await controller.authenticate()
        tor.raw_reply = (
            b"250-version=" + b"x" * (proto.MAX_LINE + 10) + b"\r\n250 OK\r\n"
        )
        with pytest.raises(ControlSocketError, match="too long"):
            await controller.get_info("version")
        assert not controller.is_alive()
        await controller.close()  # closing twice is harmless

    asyncio.run(scenario())


def test_a_reply_without_the_requested_value():
    flow = proto.get_info("version")
    assert next(flow) == "GETINFO version"
    with pytest.raises(ControlSocketError, match="no value"):
        flow.send(proto.Reply([proto.ReplyLine(code="250", divider=" ", text="OK")]))


def test_events_before_a_reply_are_skipped(fake_tor):
    tor = fake_tor()
    controller = _connect(tor)
    tor.events_before_reply = ["650 CIRC 7 BUILT", "650 STREAM 3 NEW"]
    assert controller.get_info("version") == "0.4.8.13"


# -- authentication --------------------------------------------------------------


def test_a_refused_auth_challenge_is_an_auth_error(fake_tor):
    tor = fake_tor(methods=["SAFECOOKIE"])
    tor.challenge_reply = "513 Cookie authentication is disabled"
    with pytest.raises(ControlAuthError, match="AUTHCHALLENGE failed"):
        _connect(tor)


@pytest.mark.parametrize(
    "reply",
    [
        "250 AUTHCHALLENGE SERVERNONCE=00",
        "250 AUTHCHALLENGE SERVERHASH=zz SERVERNONCE=00",
    ],
)
def test_a_malformed_auth_challenge_is_an_auth_error(fake_tor, reply):
    tor = fake_tor(methods=["SAFECOOKIE"])
    tor.challenge_reply = reply
    with pytest.raises(ControlAuthError, match="Malformed AUTHCHALLENGE"):
        _connect(tor)
    assert not any(c.startswith("AUTHENTICATE") for c in tor.commands)


# -- parsing ---------------------------------------------------------------------


def test_router_status_tolerates_a_bad_identity_but_not_a_bad_port():
    relay = proto.parse_router_status("r nick !!! d 2026-01-01 00:00:00 1.2.3.4 9001 0")
    assert (relay.fingerprint, relay.nickname, relay.or_port) == ("", "nick", 9001)
    with pytest.raises(ControlSocketError, match="Malformed router status"):
        proto.parse_router_status("r nick AAAA d 2026-01-01 00:00:00 1.2.3.4 port 0")
    with pytest.raises(ControlSocketError, match="no 'r' line"):
        proto.parse_router_status("s Exit Fast\nw Bandwidth=1")


def test_circuit_path_with_only_a_nickname():
    circuit = proto.parse_circuit_line("3 BUILT oldrelay PURPOSE=GENERAL")
    assert circuit.path == [("", "oldrelay")]


# -- concurrency -----------------------------------------------------------------


def test_one_connection_shared_by_many_threads_keeps_replies_matched(fake_tor):
    tor = fake_tor()
    for n in range(8):
        tor.info[f"key/{n}"] = f"value-{n}"
    controller = _connect(tor)
    results: dict[int, list[str]] = {}

    def worker(n):
        results[n] = [controller.get_info(f"key/{n}") for _ in range(25)]

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    controller.close()
    assert results == {n: [f"value-{n}"] * 25 for n in range(8)}


# -- client lifecycle ------------------------------------------------------------


def test_entering_the_client_without_tor_says_not_ready(unused_tcp_port):
    client = TorClient(control_port=unused_tcp_port)
    with pytest.raises(TorNotReadyError, match="not ready"):
        client.__enter__()
    assert client._session is None


def test_rotated_session_rotates_before_the_block(fake_tor):
    tor = fake_tor()
    client = TorClient(control_port=tor.port, rotate_delay=0)
    with client.rotated_session() as same:
        assert same is client
        assert tor.commands.count("SIGNAL NEWNYM") == 1


def test_fixture_yields_a_ready_client(fake_tor, monkeypatch):
    tor = fake_tor()
    monkeypatch.setattr(TorClient, "DEFAULT_CONTROL_PORT", tor.port)
    monkeypatch.setattr(
        TorClient.__init__,
        "__defaults__",
        (tor.port,) + TorClient.__init__.__defaults__[1:],
    )
    fixture = pytest_plugin.tor_client.__wrapped__()
    client = next(fixture)
    assert client.control_port == tor.port and client._session is not None
    with pytest.raises(StopIteration):
        next(fixture)
    assert client._session is None


def test_fixture_skips_when_tor_rejects_the_credentials(fake_tor, monkeypatch):
    tor = fake_tor(methods=["HASHEDPASSWORD"], password="secret")
    monkeypatch.setattr(
        TorClient.__init__,
        "__defaults__",
        (tor.port,) + TorClient.__init__.__defaults__[1:],
    )
    with pytest.raises(pytest.skip.Exception, match="rejected"):
        next(pytest_plugin.tor_client.__wrapped__())
