"""Limits that keep hostile or mistaken input from weakening the setup."""

import asyncio
import json

import pytest

from tor_session_manager import BridgeConfigError, TorClient, cli
from tor_session_manager.bridges import (
    build_bridge_config,
    parse_bridge_line,
    transport_binary,
)
from tor_session_manager.control import AsyncController, Controller
from tor_session_manager.control import _protocol as proto
from tor_session_manager.exceptions import ControlSocketError
from tor_session_manager.transport import adapt_request_kwargs

# -- control port ----------------------------------------------------------------


def test_set_options_is_a_single_command(fake_tor):
    tor = fake_tor()
    with Controller.from_port(port=tor.port, timeout=5) as controller:
        controller.authenticate()
        controller.set_options({"ExitNodes": "{de}", "Bridge": ["a", "b"]})
    assert 'SETCONF ExitNodes="{de}" Bridge="a" Bridge="b"' in tor.commands


def test_set_options_validates_its_input():
    with pytest.raises(ValueError, match="at least one"):
        next(proto.set_options({}))
    with pytest.raises(ValueError):
        next(proto.set_options({"Exit Nodes": "x"}))
    assert next(proto.set_options({"ExitNodes": []})) == "SETCONF ExitNodes"


def test_an_oversized_reply_is_cut_off(fake_tor, monkeypatch):
    tor = fake_tor()
    tor.info["big"] = "\n".join(["x" * 50] * 20)
    controller = Controller.from_port(port=tor.port, timeout=5)
    controller.authenticate()
    monkeypatch.setattr(proto, "MAX_REPLY", 200)
    with pytest.raises(ControlSocketError, match="too large"):
        controller.get_info("big")
    assert not controller.is_alive()


def test_async_oversized_reply_is_cut_off(fake_tor, monkeypatch):
    tor = fake_tor()
    tor.info["big"] = "\n".join(["x" * 50] * 20)

    async def scenario():
        controller = await AsyncController.from_port(port=tor.port, timeout=5)
        await controller.authenticate()
        monkeypatch.setattr(proto, "MAX_REPLY", 200)
        with pytest.raises(ControlSocketError, match="too large"):
            await controller.get_info("big")
        assert not controller.is_alive()

    asyncio.run(scenario())


def test_a_cancelled_command_closes_the_async_connection(fake_tor):
    tor = fake_tor()
    tor.delays["GETINFO version"] = 0.5

    async def scenario():
        controller = await AsyncController.from_port(port=tor.port, timeout=5)
        await controller.authenticate()
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(controller.get_info("version"), 0.05)
        # Its late reply must never be read as the answer to another command.
        assert not controller.is_alive()
        with pytest.raises(ControlSocketError, match="closed"):
            await controller.signal("NEWNYM")

    asyncio.run(scenario())


# -- bridges ---------------------------------------------------------------------


def test_bridge_transport_name_must_be_an_identifier():
    with pytest.raises(BridgeConfigError, match="Invalid transport name"):
        parse_bridge_line("../../bin/sh 1.2.3.4:443")
    with pytest.raises(BridgeConfigError, match="Invalid transport name"):
        parse_bridge_line("obfs4;x 1.2.3.4:443")


def test_an_unknown_transport_never_resolves_a_binary_from_path(monkeypatch):
    looked_up = []
    monkeypatch.setattr(
        "tor_session_manager.bridges.shutil.which",
        lambda name: looked_up.append(name) or f"/usr/bin/{name}",
    )
    with pytest.raises(BridgeConfigError, match="Unknown pluggable transport"):
        transport_binary("python3")
    with pytest.raises(BridgeConfigError, match="Unknown pluggable transport"):
        build_bridge_config(["python3 1.2.3.4:443"])
    assert looked_up == []
    # An explicit path is the way to use a transport the library does not know.
    config = build_bridge_config(
        ["mine 1.2.3.4:443"], transport_paths={"mine": "/opt/mine"}
    )
    assert config["ClientTransportPlugin"] == ["mine exec /opt/mine"]


# -- impersonate request options -------------------------------------------------


@pytest.mark.parametrize(
    "option",
    ["proxy_auth", "verify", "interface", "curl_options", "http_version", "doh_url"],
)
def test_impersonate_rejects_options_that_change_route_or_tls(option):
    with pytest.raises(ValueError, match=option):
        adapt_request_kwargs({option: "x"}, "chrome")


def test_impersonate_keeps_ordinary_options():
    kwargs = {"params": {"a": 1}, "headers": {}, "follow_redirects": False}
    assert adapt_request_kwargs(kwargs, "chrome") == {
        "params": {"a": 1},
        "headers": {},
        "allow_redirects": False,
    }
    # Without impersonate nothing is filtered: httpx validates its own options.
    assert adapt_request_kwargs({"extensions": {}}, None) == {"extensions": {}}


def test_client_rejects_a_forbidden_impersonate_option_before_sending(fake_socks):
    pytest.importorskip("curl_cffi")
    socks = fake_socks()
    client = TorClient(socks_port=socks.port, impersonate="chrome")
    with pytest.raises(ValueError, match="proxy_auth"):
        client.request("http://target.invalid/", proxy_auth=("a", "b"))
    assert socks.connects == []


# -- CLI password ----------------------------------------------------------------


class _Client:
    DEFAULT_CONTROL_PORT = 9051
    DEFAULT_SOCKS_PORT = 9050
    seen: list = []

    def __init__(self, **kwargs):
        _Client.seen.append(kwargs["password"])

    def get_ip(self):
        return "1.2.3.4"


@pytest.fixture
def cli_passwords(monkeypatch):
    _Client.seen = []
    monkeypatch.setattr(cli, "TorClient", _Client)
    monkeypatch.delenv(cli.PASSWORD_ENV, raising=False)
    return _Client.seen


def test_cli_reads_the_password_from_a_file(cli_passwords, tmp_path, capsys):
    secret = tmp_path / "password"
    secret.write_text("from-file\n")
    assert cli.main(["ip", "--password-file", str(secret)]) == 0
    assert cli_passwords == ["from-file"]


def test_cli_reads_the_password_from_the_environment(cli_passwords, monkeypatch):
    monkeypatch.setenv(cli.PASSWORD_ENV, "from-env")
    assert cli.main(["ip"]) == 0
    assert cli.main(["ip", "--password", "from-flag"]) == 0
    assert cli_passwords == ["from-env", "from-flag"]


def test_cli_without_any_password_passes_none(cli_passwords):
    assert cli.main(["ip"]) == 0
    assert cli_passwords == [None]


def test_cli_password_sources_are_exclusive_and_must_be_readable(
    cli_passwords, tmp_path, capsys
):
    secret = tmp_path / "password"
    secret.write_text("x")
    with pytest.raises(SystemExit):
        cli.main(["ip", "--password", "a", "--password-file", str(secret)])
    with pytest.raises(SystemExit):
        cli.main(["ip", "--password-file", str(tmp_path / "missing")])
    assert "cannot read --password-file" in capsys.readouterr().err
    assert cli_passwords == []


def test_cli_redacts_a_password_that_came_from_a_file(
    cli_passwords, tmp_path, capsys, monkeypatch
):
    from tor_session_manager.exceptions import TorSessionError

    def boom(self):
        raise TorSessionError("failed with password from-file")

    monkeypatch.setattr(_Client, "get_ip", boom)
    secret = tmp_path / "password"
    secret.write_text("from-file\n")
    assert cli.main(["ip", "--json", "--password-file", str(secret)]) == 1
    assert json.loads(capsys.readouterr().out) == {
        "error": "failed with password [redacted]"
    }
