import asyncio
import base64
import os
import socket
import stat
import sys
import textwrap
import threading
from unittest.mock import Mock

import pytest

from tor_session_manager import diagnostics
from tor_session_manager.client import TorClient
from tor_session_manager.control import (
    AsyncController,
    Controller,
    launch_tor,
    open_async_controller,
    open_controller,
)
from tor_session_manager.control import _protocol as proto
from tor_session_manager.exceptions import (
    ControlAuthError,
    ControlReplyError,
    ControlSocketError,
    TorConnectionError,
)

FP_A = "A" * 40
FP_B = "B" * 40
FP_C = "C" * 40


def _connect(tor, password=None):
    controller = Controller.from_port(port=tor.port, timeout=5)
    controller.authenticate(password)
    return controller


# -- protocol parsing (no sockets) ---------------------------------------------


def _feed(lines):
    parser = proto.ReplyParser()
    replies = [parser.feed(line) for line in lines]
    return [r for r in replies if r is not None]


def test_parser_handles_mid_and_data_lines_with_dot_unescaping():
    (reply,) = _feed(["250+key=", "first", "..dotted", ".", "250-other=1", "250 OK"])
    assert reply.ok and reply.code == "250"
    assert reply.lines[0].data == "first\n.dotted"
    assert reply.lines[1].text == "other=1"


def test_parser_rejects_a_listener_that_is_not_a_control_port():
    with pytest.raises(ControlSocketError, match="control port"):
        _feed(["HTTP/1.0 501 Tor is not an HTTP Proxy"])


def test_events_are_flagged():
    (reply,) = _feed(["650 CIRC 1 BUILT"])
    assert reply.is_event and not reply.ok


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("plain", "plain"), ('"a \\"b\\" \\\\c"', 'a "b" \\c'), ('"x\\ny"', "x\ny")],
)
def test_unquote(raw, expected):
    assert proto.unquote(raw) == expected


def test_quote_round_trips_and_rejects_line_breaks():
    value = 'say "hi" \\ there'
    assert proto.unquote(proto.quote(value)) == value
    with pytest.raises(ValueError):
        proto.quote("a\r\nSIGNAL HALT")


def test_parse_kv_reads_quoted_values():
    attrs = proto.parse_kv('AUTH METHODS=COOKIE,SAFECOOKIE COOKIEFILE="/a b/c"')
    assert attrs == {"METHODS": "COOKIE,SAFECOOKIE", "COOKIEFILE": "/a b/c"}


def test_parse_circuit_line_full():
    circuit = proto.parse_circuit_line(
        f"7 BUILT ${FP_A}~guard,${FP_B}~middle,${FP_C}~exit "
        "BUILD_FLAGS=NEED_CAPACITY,NEED_UPTIME PURPOSE=GENERAL "
        "TIME_CREATED=2026-12-20T10:00:00.000000"
    )
    assert circuit.id == "7" and circuit.status == "BUILT"
    assert circuit.path == [(FP_A, "guard"), (FP_B, "middle"), (FP_C, "exit")]
    assert circuit.build_flags == ("NEED_CAPACITY", "NEED_UPTIME")
    assert circuit.purpose == "GENERAL"
    assert circuit.created == "2026-12-20T10:00:00.000000"


def test_parse_circuit_line_without_path_and_old_formats():
    launched = proto.parse_circuit_line("3 LAUNCHED PURPOSE=GENERAL")
    assert launched.path == [] and launched.purpose == "GENERAL"
    old = proto.parse_circuit_line(f"4 EXTENDED ${FP_A}=nick,${FP_B}")
    assert old.path == [(FP_A, "nick"), (FP_B, None)]
    with pytest.raises(ControlSocketError):
        proto.parse_circuit_line("garbage")


def test_parse_router_status():
    identity = base64.b64encode(bytes.fromhex(FP_A)).decode().rstrip("=")
    text = f"r exit1 {identity} digest 2026-12-20 10:00:00 198.51.100.7 9001 0\ns Exit"
    relay = proto.parse_router_status(text)
    assert relay.nickname == "exit1"
    assert relay.address == "198.51.100.7"
    assert relay.or_port == 9001
    assert relay.fingerprint == FP_A
    with pytest.raises(ControlSocketError):
        proto.parse_router_status("s Exit")


@pytest.mark.parametrize("key", ["a b", "x\r\nSIGNAL HALT", ""])
def test_keywords_cannot_inject_commands(key):
    with pytest.raises(ValueError):
        next(proto.get_info(key))


def test_network_status_requires_a_fingerprint():
    with pytest.raises(ValueError):
        next(proto.get_network_status("not-a-fingerprint"))


def test_reset_conf_needs_keys():
    with pytest.raises(ValueError):
        next(proto.reset_conf())


# -- authentication -------------------------------------------------------------


def test_null_auth(fake_tor):
    tor = fake_tor(methods=["NULL"])
    with _connect(tor) as controller:
        assert controller.get_info("version") == "0.4.8.13"
    assert tor.commands[:2] == ["PROTOCOLINFO 1", "AUTHENTICATE"]


def test_password_auth_quotes_the_password(fake_tor):
    tor = fake_tor(methods=["HASHEDPASSWORD"], password='p"w')
    with _connect(tor, password='p"w') as controller:
        controller.signal("NEWNYM")
    assert tor.commands[1] == 'AUTHENTICATE "p\\"w"'


def test_wrong_password_is_an_auth_error(fake_tor):
    tor = fake_tor(methods=["HASHEDPASSWORD"], password="right")
    with pytest.raises(ControlAuthError, match="Authentication failed"):
        _connect(tor, password="wrong")


def test_password_required_but_missing(fake_tor):
    tor = fake_tor(methods=["HASHEDPASSWORD"], password="right")
    with pytest.raises(ControlAuthError, match="requires a password"):
        _connect(tor)


def test_safecookie_is_preferred_over_cookie(fake_tor):
    tor = fake_tor(methods=["COOKIE", "SAFECOOKIE"])
    with _connect(tor) as controller:
        controller.signal("NEWNYM")
    assert tor.commands[1].startswith("AUTHCHALLENGE SAFECOOKIE ")


def test_safecookie_refuses_a_server_that_does_not_know_the_cookie(fake_tor):
    tor = fake_tor(methods=["SAFECOOKIE"])
    tor.tamper_server_hash = True
    with pytest.raises(ControlAuthError, match="does not match"):
        _connect(tor)
    assert not any(c.startswith("AUTHENTICATE") for c in tor.commands)


def test_plain_cookie_auth_is_refused_without_sending_the_cookie(fake_tor):
    tor = fake_tor(methods=["COOKIE"])
    with pytest.raises(ControlAuthError, match="without SAFECOOKIE"):
        _connect(tor)
    assert tor.commands == ["PROTOCOLINFO 1"]


def test_unreadable_cookie_is_an_auth_error(fake_tor):
    tor = fake_tor(methods=["SAFECOOKIE"])
    tor.cookie_file.write_bytes(b"short")
    with pytest.raises(ControlAuthError, match="32 bytes"):
        _connect(tor)
    tor.cookie_file.unlink()
    with pytest.raises(ControlAuthError, match="Cannot read"):
        _connect(tor)


def test_no_supported_method(fake_tor):
    tor = fake_tor(methods=["MAGIC"])
    with pytest.raises(ControlAuthError, match="MAGIC"):
        _connect(tor)


# -- commands -------------------------------------------------------------------


def test_commands_round_trip(fake_tor):
    tor = fake_tor()
    tor.info["circuit-status"] = (
        f"1 BUILT ${FP_A}~a,${FP_C}~c PURPOSE=GENERAL\n2 LAUNCHED PURPOSE=GENERAL"
    )
    identity = base64.b64encode(bytes.fromhex(FP_C)).decode().rstrip("=")
    tor.info[f"ns/id/{FP_C}"] = f"r c {identity} d 2026-12-20 10:00:00 192.0.2.9 443 0"
    with _connect(tor) as controller:
        controller.set_conf("ExitNodes", "{us},{de}")
        controller.set_conf("Bridge", ["obfs4 1.2.3.4:443 x", "obfs4 5.6.7.8:443 y"])
        controller.reset_conf("ExitNodes", "StrictNodes")
        circuits = controller.get_circuits()
        relay = controller.get_network_status("$" + FP_C)
        assert controller.is_alive()
    assert not controller.is_alive()
    assert 'SETCONF ExitNodes="{us},{de}"' in tor.commands
    assert (
        'SETCONF Bridge="obfs4 1.2.3.4:443 x" Bridge="obfs4 5.6.7.8:443 y"'
        in tor.commands
    )
    assert "RESETCONF ExitNodes StrictNodes" in tor.commands
    assert [c.id for c in circuits] == ["1", "2"]
    assert relay.address == "192.0.2.9"


def test_error_reply_raises_with_code(fake_tor):
    tor = fake_tor()
    with _connect(tor) as controller:
        with pytest.raises(ControlReplyError) as error:
            controller.get_info("no-such-key")
        assert error.value.code == "552"
        controller.signal("NEWNYM")  # the connection is still usable


def test_async_events_are_skipped(fake_tor):
    tor = fake_tor()
    tor.events_before_reply = ["650-CIRC 9 BUILT", "650 CIRC 9 CLOSED"]
    with _connect(tor) as controller:
        assert controller.get_info("version") == "0.4.8.13"


def test_non_control_listener_and_closed_connection(fake_tor):
    tor = fake_tor()
    tor.raw_reply = b"HTTP/1.0 501 Tor is not an HTTP Proxy\r\n"
    controller = Controller.from_port(port=tor.port, timeout=5)
    with pytest.raises(ControlSocketError, match="control port"):
        controller.authenticate()
    assert not controller.is_alive()
    with pytest.raises(ControlSocketError, match="closed"):
        controller.get_info("version")

    tor.raw_reply = b""
    with pytest.raises(ControlSocketError, match="closed"):
        Controller.from_port(port=tor.port, timeout=5).authenticate()


def test_connect_failure_is_a_socket_error():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    with pytest.raises(ControlSocketError, match="Cannot connect"):
        Controller.from_port(port=port, timeout=1)


def test_open_controller_closes_on_auth_failure(fake_tor, monkeypatch):
    tor = fake_tor(methods=["HASHEDPASSWORD"], password="right")
    closed = []
    original = Controller.close
    monkeypatch.setattr(
        Controller, "close", lambda self: (closed.append(1), original(self))
    )
    with pytest.raises(ControlAuthError):
        open_controller(tor.port, "wrong")
    assert closed


def test_open_controller_rejects_unknown_backend():
    with pytest.raises(ValueError, match="control_backend"):
        open_controller(9051, backend="telnet")
    with pytest.raises(ValueError, match="control_backend"):
        TorClient(control_backend="telnet")


def test_stem_backend_is_still_available(monkeypatch):
    stem_control = pytest.importorskip("stem.control")
    fake = Mock()
    monkeypatch.setattr(stem_control.Controller, "from_port", Mock(return_value=fake))
    assert open_controller(9051, "pw", backend="stem") is fake
    fake.authenticate.assert_called_once_with(password="pw")

    fake.authenticate.side_effect = RuntimeError("nope")
    with pytest.raises(RuntimeError):
        open_controller(9051, backend="stem")
    fake.close.assert_called_once_with()


# -- async ----------------------------------------------------------------------


def test_async_controller(fake_tor):
    tor = fake_tor(methods=["SAFECOOKIE"])
    tor.info["circuit-status"] = f"5 BUILT ${FP_A}~a PURPOSE=GENERAL"

    async def scenario():
        async with await open_async_controller(tor.port) as controller:
            assert await controller.get_info("version") == "0.4.8.13"
            await controller.signal("NEWNYM")
            await controller.set_conf("ExitNodes", "{de}")
            await controller.reset_conf("ExitNodes")
            assert [c.id for c in await controller.get_circuits()] == ["5"]
            with pytest.raises(ControlReplyError):
                await controller.get_network_status(FP_B)
            assert controller.is_alive()
        assert not controller.is_alive()

    asyncio.run(scenario())
    assert "SIGNAL NEWNYM" in tor.commands


def test_async_controller_errors(fake_tor):
    tor = fake_tor(methods=["HASHEDPASSWORD"], password="pw")

    async def scenario():
        with pytest.raises(ControlAuthError):
            await open_async_controller(tor.port, "nope")
        tor.raw_reply = b"SSH-2.0-OpenSSH\r\n"
        controller = await AsyncController.from_port(port=tor.port, timeout=5)
        with pytest.raises(ControlSocketError):
            await controller.authenticate()
        with pytest.raises(ControlSocketError, match="closed"):
            await controller.signal("NEWNYM")

    asyncio.run(scenario())


def test_async_controller_times_out_on_a_silent_listener():
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    release = threading.Event()

    def serve():
        conn, _ = server.accept()
        with conn:
            release.wait(5)

    threading.Thread(target=serve, daemon=True).start()

    async def scenario():
        controller = await AsyncController.from_port(
            port=server.getsockname()[1], timeout=0.1
        )
        with pytest.raises(ControlSocketError, match="failed"):
            await controller.authenticate()

    try:
        asyncio.run(scenario())
    finally:
        release.set()
        server.close()


def test_async_connect_failure():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    with pytest.raises(ControlSocketError, match="Cannot connect"):
        asyncio.run(AsyncController.from_port(port=port, timeout=1))


# -- TorClient and diagnostics against the fake ----------------------------------


def test_tor_client_uses_native_controller(fake_tor, monkeypatch):
    tor = fake_tor(methods=["SAFECOOKIE"])
    client = TorClient(control_port=tor.port, rotate_delay=0)
    assert client.is_ready() is True
    client.rotate()
    client.set_exit_nodes(countries=["US"], strict=False)
    client.reset_exit_nodes()
    assert "SIGNAL NEWNYM" in tor.commands
    assert 'SETCONF ExitNodes="{us}" StrictNodes="0"' in tor.commands


def test_tor_client_reports_auth_failure_as_such(fake_tor):
    tor = fake_tor(methods=["HASHEDPASSWORD"], password="right")
    client = TorClient(control_port=tor.port, password="wrong")
    with pytest.raises(TorConnectionError):
        client.rotate()
    # Not "Tor is not ready": waiting would not fix a wrong password.
    with pytest.raises(ControlAuthError, match="rejected authentication"):
        client.is_ready()
    with pytest.raises(ControlAuthError):
        client.__enter__()


def test_tor_client_lists_circuits_with_exit_country(fake_tor):
    tor = fake_tor()
    identity = base64.b64encode(bytes.fromhex(FP_C)).decode().rstrip("=")
    tor.info["circuit-status"] = (
        f"1 BUILT ${FP_A}~g,${FP_C}~x PURPOSE=GENERAL "
        "TIME_CREATED=2026-12-20T10:00:00.000000"
    )
    tor.info[f"ns/id/{FP_C}"] = f"r x {identity} d 2026-12-20 10:00:00 192.0.2.9 443 0"
    tor.info["ip-to-country/192.0.2.9"] = "de"
    info = TorClient(control_port=tor.port).get_circuit_info()
    assert info.exit_country == "de"
    assert info.created == "2026-12-20T10:00:00.000000"


def test_diagnostics_against_fake_tor(fake_tor):
    tor = fake_tor(methods=["HASHEDPASSWORD"], password="right")
    client = Mock(
        control_port=tor.port,
        socks_port=1,
        password="wrong",
        control_host="127.0.0.1",
        socks_host="127.0.0.1",
        control_socket=None,
    )
    result = diagnostics.collect_diagnostics(client)
    assert result["checks"]["controller"]["status"] == "ok"
    assert result["checks"]["authentication"]["status"] == "failed"

    client.password = "right"
    result = diagnostics.collect_diagnostics(client)
    assert result["checks"]["authentication"]["status"] == "ok"
    assert result["checks"]["bootstrap"]["progress"] == 100


# -- launching Tor ----------------------------------------------------------------


def _fake_tor_binary(tmp_path, body):
    script = tmp_path / "fake-tor"
    script.write_text(f"#!{sys.executable}\n" + textwrap.dedent(body))
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return str(script)


@pytest.mark.skipif(os.name == "nt", reason="uses a shebang script")
def test_launch_tor_waits_for_bootstrap_and_writes_torrc(tmp_path):
    record = tmp_path / "torrc-copy"
    tor_cmd = _fake_tor_binary(
        tmp_path,
        f"""
        import sys, time
        torrc = open(sys.argv[2]).read()
        open({str(record)!r}, "w").write(torrc)
        print("[notice] Bootstrapped 50% (loading)", flush=True)
        print("[notice] Bootstrapped 100% (done): Done", flush=True)
        for _ in range(20000):
            print("[notice] chatty log line that must not block tor", flush=True)
        time.sleep(30)
        """,
    )
    process = launch_tor(
        {"SocksPort": "9150", "Bridge": ["obfs4 1.2.3.4:1 a", "obfs4 5.6.7.8:2 b"]},
        tor_cmd=tor_cmd,
        timeout=10,
    )
    try:
        torrc = record.read_text().splitlines()
        assert "SocksPort 9150" in torrc
        assert (
            "Bridge obfs4 1.2.3.4:1 a" in torrc and "Bridge obfs4 5.6.7.8:2 b" in torrc
        )
        assert "Log notice stdout" in torrc
        assert f"__OwningControllerProcess {os.getpid()}" in torrc
        assert process.poll() is None
    finally:
        process.kill()
        process.wait()
    assert not list(tmp_path.glob("tor-session-*.torrc"))


@pytest.mark.skipif(os.name == "nt", reason="uses a shebang script")
def test_launch_tor_reports_early_exit(tmp_path):
    tor_cmd = _fake_tor_binary(
        tmp_path,
        """
        print("[err] Could not bind to 127.0.0.1:9150: Address already in use")
        raise SystemExit(1)
        """,
    )
    with pytest.raises(OSError, match="Address already in use"):
        launch_tor({"Log": "notice stdout"}, tor_cmd=tor_cmd, timeout=10)


@pytest.mark.skipif(os.name == "nt", reason="uses a shebang script")
def test_launch_tor_times_out(tmp_path):
    tor_cmd = _fake_tor_binary(tmp_path, "import time\ntime.sleep(30)\n")
    with pytest.raises(OSError, match="did not bootstrap"):
        launch_tor({}, tor_cmd=tor_cmd, timeout=0.3, take_ownership=False)


def test_launch_tor_rejects_line_breaks():
    with pytest.raises(ValueError, match="line break"):
        launch_tor({"SocksPort": "9150\nControlPort 1"}, tor_cmd="unused")


def test_launch_tor_missing_binary():
    with pytest.raises(OSError):
        launch_tor({}, tor_cmd="/nonexistent/tor-binary", timeout=1)
