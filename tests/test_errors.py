"""The error contract: which exception each kind of failure raises."""

import asyncio
import socket
import warnings

import httpx
import pytest

import tor_session_manager.control as control
from tor_session_manager import (
    ControlAuthError,
    ControllerError,
    ControlReplyError,
    ControlSocketError,
    TorClient,
    TorClientAsync,
    TorConnectionError,
    TorLaunchError,
    TorSessionError,
)
from tor_session_manager.control import launch_tor
from tor_session_manager.transport import httpx_errors


def _closed_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


# -- hierarchy -------------------------------------------------------------------


def test_only_connection_level_control_errors_are_connection_errors():
    assert issubclass(ControllerError, TorSessionError)
    assert not issubclass(ControllerError, TorConnectionError)
    assert issubclass(ControlSocketError, (ControllerError, TorConnectionError))
    assert issubclass(ControlAuthError, (ControllerError, TorConnectionError))
    assert issubclass(ControlSocketError, TorConnectionError)
    assert issubclass(ControlAuthError, TorConnectionError)
    assert not issubclass(ControlReplyError, TorConnectionError)
    assert issubclass(TorLaunchError, (TorSessionError, OSError))
    assert issubclass(TorLaunchError, OSError)


# -- control port ----------------------------------------------------------------


def test_a_refused_command_is_a_reply_error_not_a_connection_error(fake_tor):
    tor = fake_tor()
    tor.conf_error = "Unrecognized option: bad exit"
    client = TorClient(control_port=tor.port)
    with pytest.raises(ControlReplyError, match="Unrecognized option") as error:
        client.set_exit_nodes(countries=["de"])
    assert error.value.code == "552"
    assert not isinstance(error.value, TorConnectionError)


def test_async_refused_command_is_a_reply_error(fake_tor):
    tor = fake_tor()
    tor.conf_error = "Unrecognized option"
    client = TorClientAsync(control_port=tor.port)
    with pytest.raises(ControlReplyError):
        asyncio.run(client.set_exit_nodes(countries=["de"]))


def test_no_tor_listening_is_not_ready_rather_than_an_error():
    client = TorClient(control_port=_closed_port())
    assert client.is_ready() is False
    with pytest.raises(ControlSocketError):
        client.rotate()


def test_foreign_controller_errors_become_controller_errors(monkeypatch):
    class Controller:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def set_options(self, *args):
            raise RuntimeError("backend exploded")

    client = TorClient()
    monkeypatch.setattr(client, "_get_controller", Controller)
    with pytest.raises(ControllerError, match="backend exploded"):
        client.set_exit_nodes(countries=["de"])
    with pytest.raises(ValueError):  # argument errors stay ValueError
        client.set_exit_nodes()


# -- stem backend ----------------------------------------------------------------


def test_stem_backend_is_deprecated():
    pytest.importorskip("stem")
    with pytest.warns(DeprecationWarning, match="stem"):
        TorClient(control_backend="stem")


def test_stem_backend_without_stem_fails_at_construction(monkeypatch):
    monkeypatch.setattr(control.importlib.util, "find_spec", lambda name: None)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        with pytest.raises(ImportError, match=r"tor-session-manager\[stem\]"):
            TorClient(control_backend="stem")


# -- launching Tor ---------------------------------------------------------------


def test_missing_tor_binary_is_a_launch_error(tmp_path):
    with pytest.raises(TorLaunchError, match="Cannot start"):
        launch_tor({}, tor_cmd=str(tmp_path / "no-such-tor"))


# -- HTTP ------------------------------------------------------------------------


def test_http_failures_are_httpx_errors():
    client = TorClient(socks_port=_closed_port())
    with pytest.raises(httpx.HTTPError):
        client.request("http://target.invalid/", timeout=5)


def test_http_failures_are_httpx_errors_with_impersonate():
    pytest.importorskip("curl_cffi")
    client = TorClient(socks_port=_closed_port(), impersonate="chrome")
    with pytest.raises(httpx.HTTPError) as error:
        client.request("http://target.invalid/", timeout=5)
    assert type(error.value.__cause__).__module__.startswith("curl_cffi")


def test_async_http_failures_are_httpx_errors_with_impersonate():
    pytest.importorskip("curl_cffi")

    async def scenario():
        client = TorClientAsync(socks_port=_closed_port(), impersonate="chrome")
        client._session = client._new_session()
        try:
            await client.request("http://target.invalid/", timeout=5)
        finally:
            await client._session.close()

    with pytest.raises(httpx.HTTPError):
        asyncio.run(scenario())


@pytest.mark.parametrize(
    ("curl_name", "expected"),
    [
        ("ConnectTimeout", httpx.ConnectTimeout),
        ("ReadTimeout", httpx.ReadTimeout),
        ("Timeout", httpx.ReadTimeout),
        ("ProxyError", httpx.ProxyError),
        ("TooManyRedirects", httpx.TooManyRedirects),
        ("DNSError", httpx.ConnectError),
        ("SSLError", httpx.ConnectError),
        ("ConnectionError", httpx.ConnectError),
        ("InvalidURL", httpx.TransportError),
    ],
)
def test_curl_errors_map_to_their_httpx_kind(curl_name, expected):
    curl = pytest.importorskip("curl_cffi.requests.exceptions")
    with pytest.raises(httpx.HTTPError) as error:
        with httpx_errors("chrome"):
            raise getattr(curl, curl_name)("boom")
    assert type(error.value) is expected and str(error.value) == "boom"


def test_without_impersonate_errors_pass_through_untouched():
    with pytest.raises(KeyError):
        with httpx_errors(None):
            raise KeyError("x")
