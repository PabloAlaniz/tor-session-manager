"""
Integration tests against a real ``tor`` binary.

Two tiers, both opt-in so the default suite stays offline and fast:

- ``TSM_TOR_INTEGRATION=1``: starts a private Tor with ``DisableNetwork 1`` and
  exercises the control port for real (authentication, GETINFO, SETCONF,
  SIGNAL, circuits, diagnostics, launching). No Internet access needed.
- ``TSM_TOR_NETWORK=1`` as well: launches a Tor that bootstraps for real and
  checks exit IPs, rotation, circuits, the pool and the async client.
"""

import asyncio
import os
import re
import shutil
import socket
import subprocess
import tempfile
import time

import pytest

from tor_session_manager import TorClient, TorClientAsync, diagnostics
from tor_session_manager.control import (
    launch_tor,
    open_async_controller,
    open_controller,
)
from tor_session_manager.exceptions import ControlAuthError, ControlReplyError

TOR = shutil.which("tor")
pytestmark = pytest.mark.skipif(
    not (TOR and os.environ.get("TSM_TOR_INTEGRATION") == "1"),
    reason="set TSM_TOR_INTEGRATION=1 with tor on PATH",
)
network = pytest.mark.skipif(
    os.environ.get("TSM_TOR_NETWORK") != "1", reason="set TSM_TOR_NETWORK=1"
)


def _free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _hash_password(password):
    out = subprocess.run(
        [TOR, "--hash-password", password, "--quiet"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return re.search(r"16:[0-9A-F]+", out).group(0)


class OfflineTor:
    """A private Tor with networking disabled: the control port still works."""

    def __init__(self, tmp_path, password=None, extra_args=()):
        self.control_port = _free_port()
        self.socks_port = _free_port()
        self.password = password
        tmp_path.mkdir(parents=True, exist_ok=True)
        self.log = tmp_path / "tor.log"
        # An empty torrc of its own: the system one must not change the setup.
        torrc = tmp_path / "torrc"
        torrc.write_text("")
        args = [
            TOR,
            "-f", str(torrc),
            "--defaults-torrc", str(torrc),
            "--DataDirectory", str(tmp_path / "data"),
            "--ControlPort", str(self.control_port),
            "--SocksPort", str(self.socks_port),
            "--DisableNetwork", "1",
            "--Log", "notice stdout",
        ]  # fmt: skip
        if password:
            args += ["--HashedControlPassword", _hash_password(password)]
        else:
            args += ["--CookieAuthentication", "1"]
        args += list(extra_args)
        with open(self.log, "w") as log:
            self.process = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            try:
                socket.create_connection(("127.0.0.1", self.control_port), 1).close()
                return
            except OSError:
                time.sleep(0.1)
        self.stop()
        raise RuntimeError(
            f"tor did not open its control port:\n{self.log.read_text()}"
        )

    def stop(self):
        self.process.terminate()
        try:
            self.process.wait(10)
        except subprocess.TimeoutExpired:
            self.process.kill()


@pytest.fixture
def offline_tor(tmp_path):
    started = []

    def start(**kwargs):
        tor = OfflineTor(tmp_path / str(len(started)), **kwargs)
        started.append(tor)
        return tor

    yield start
    for tor in started:
        tor.stop()


# -- control port, no network ------------------------------------------------------


def test_cookie_auth_and_basic_commands(offline_tor):
    tor = offline_tor()
    with open_controller(tor.control_port) as controller:
        assert re.match(r"\d+\.\d+\.\d+", controller.get_info("version"))
        assert "PROGRESS=" in controller.get_info("status/bootstrap-phase")
        assert controller.get_circuits() == []  # no network, no circuits
        controller.signal("NEWNYM")


def test_password_auth(offline_tor):
    tor = offline_tor(password='p"a ss\\word')
    with open_controller(tor.control_port, 'p"a ss\\word') as controller:
        assert controller.get_info("version")
    with pytest.raises(ControlAuthError):
        open_controller(tor.control_port, "wrong")
    with pytest.raises(ControlAuthError, match="password"):
        open_controller(tor.control_port)


def test_setconf_and_resetconf_reach_tor(offline_tor):
    tor = offline_tor()
    client = TorClient(control_port=tor.control_port, socks_port=tor.socks_port)
    client.set_exit_nodes(countries=["de", "NL"], strict=True)
    with open_controller(tor.control_port) as controller:
        config = controller.get_info("config-text")
    assert "ExitNodes {de},{nl}" in config
    assert "StrictNodes 1" in config

    client.reset_exit_nodes()
    with open_controller(tor.control_port) as controller:
        config = controller.get_info("config-text")
    assert "ExitNodes" not in config


def test_pinned_exit_puts_back_the_configured_exit(offline_tor):
    tor = offline_tor(extra_args=["--ExitNodes", "{us}", "--StrictNodes", "1"])
    client = TorClient(
        control_port=tor.control_port, socks_port=tor.socks_port, rotate_delay=0
    )

    def exit_settings():
        with open_controller(tor.control_port) as controller:
            return controller.get_conf("ExitNodes"), controller.get_conf("StrictNodes")

    assert exit_settings() == (["{us}"], ["1"])
    with client.pinned_exit(countries=["de"], strict=False):
        assert exit_settings() == (["{de}"], ["0"])
    assert exit_settings() == (["{us}"], ["1"])


def test_getconf_default_and_streams(offline_tor):
    tor = offline_tor()
    with open_controller(tor.control_port) as controller:
        assert controller.get_conf("ExitNodes") == []
        assert controller.get_conf("StrictNodes") == ["0"]
        assert controller.get_streams() == []  # no network, no streams
    client = TorClient(
        control_port=tor.control_port, socks_port=tor.socks_port, rotate_delay=0
    )
    with client.pinned_exit(countries=["de"]):
        pass
    with open_controller(tor.control_port) as controller:
        assert "ExitNodes" not in controller.get_info("config-text")


@pytest.mark.skipif(not hasattr(socket, "AF_UNIX"), reason="needs Unix sockets")
def test_control_unix_socket(offline_tor):
    # Short path: Unix socket paths are limited to about 100 bytes.
    directory = tempfile.mkdtemp(prefix="tsm")
    path = os.path.join(directory, "control")
    try:
        offline_tor(extra_args=["--ControlSocket", path])
        deadline = time.monotonic() + 30
        while not os.path.exists(path) and time.monotonic() < deadline:
            time.sleep(0.1)
        client = TorClient(control_socket=path, control_port=1, rotate_delay=0)
        client.rotate()
        with open_controller(1, socket_path=path) as controller:
            assert controller.get_info("version")

        async def version():
            async with await open_async_controller(1, socket_path=path) as controller:
                return await controller.get_info("version")

        assert asyncio.run(version())
    finally:
        shutil.rmtree(directory, ignore_errors=True)


def test_errors_from_tor(offline_tor):
    tor = offline_tor()
    with open_controller(tor.control_port) as controller:
        with pytest.raises(ControlReplyError) as error:
            controller.get_info("no/such/key")
        assert error.value.code == "552"
        with pytest.raises(ControlReplyError):
            controller.signal("NOT_A_SIGNAL")
        with pytest.raises(ControlReplyError):
            controller.set_conf("NotARealOption", "1")
        assert controller.get_info("version")  # still usable


def test_matches_stem(offline_tor):
    pytest.importorskip("stem")
    tor = offline_tor()
    with open_controller(tor.control_port) as native:
        with open_controller(tor.control_port, backend="stem") as stem:
            for key in ("version", "status/bootstrap-phase", "config-file"):
                assert native.get_info(key) == stem.get_info(key)


def test_async_controller(offline_tor):
    tor = offline_tor()

    async def scenario():
        async with await open_async_controller(tor.control_port) as controller:
            version = await controller.get_info("version")
            await controller.set_conf("ExitNodes", "{se}")
            await controller.reset_conf("ExitNodes")
            await controller.signal("NEWNYM")
            return version

    assert asyncio.run(scenario())
    client = TorClientAsync(control_port=tor.control_port, rotate_delay=0)
    assert asyncio.run(client.is_ready()) is False  # never bootstraps offline
    asyncio.run(client.rotate())


def test_client_and_diagnostics_see_an_unbootstrapped_tor(offline_tor):
    tor = offline_tor()
    client = TorClient(control_port=tor.control_port, socks_port=tor.socks_port)
    assert client.is_ready() is False
    result = diagnostics.collect_diagnostics(client)
    checks = result["checks"]
    assert checks["controller"]["status"] == "ok"
    assert checks["authentication"]["status"] == "ok"
    assert checks["bootstrap"]["status"] == "failed"
    assert isinstance(checks["bootstrap"]["progress"], int)
    # DisableNetwork also keeps the SOCKS listener closed.
    assert checks["socks"]["status"] == "failed"
    assert checks["connectivity"]["status"] == "not_checked"


def test_non_control_port_is_reported_as_controller_failure(offline_tor):
    tor = offline_tor()
    client = TorClient(control_port=tor.socks_port, socks_port=tor.socks_port)
    checks = diagnostics.collect_diagnostics(client)["checks"]
    assert checks["controller"]["status"] == "failed"
    assert checks["authentication"]["status"] == "not_checked"


def test_launch_tor_reports_real_errors(tmp_path):
    with pytest.raises(OSError, match="NoSuchOption|Unknown option|unknown"):
        launch_tor(
            {"NoSuchOption": "1", "DataDirectory": str(tmp_path)},
            tor_cmd=TOR,
            timeout=30,
        )


def test_launch_tor_times_out_without_network(tmp_path):
    start = time.monotonic()
    with pytest.raises(OSError, match="did not bootstrap"):
        launch_tor(
            {
                "DataDirectory": str(tmp_path),
                "DisableNetwork": "1",
                "SocksPort": str(_free_port()),
                "ControlPort": str(_free_port()),
            },
            tor_cmd=TOR,
            timeout=3,
        )
    assert time.monotonic() - start < 15


# -- full network ------------------------------------------------------------------


@pytest.fixture(scope="module")
def live_tor(tmp_path_factory):
    control_port, socks_port = _free_port(), _free_port()
    process = launch_tor(
        {
            "DataDirectory": str(tmp_path_factory.mktemp("tor")),
            "SocksPort": str(socks_port),
            "ControlPort": str(control_port),
            "CookieAuthentication": "1",
        },
        tor_cmd=TOR,
        timeout=180,
    )
    yield control_port, socks_port
    process.terminate()
    process.wait(10)


@network
def test_live_ip_rotation_and_circuits(live_tor):
    control_port, socks_port = live_tor
    with TorClient(
        control_port=control_port, socks_port=socks_port, rotate_delay=3
    ) as client:
        assert client.is_ready()
        first = client.get_ip()
        assert client.wait_for_new_ip(previous_ip=first, max_attempts=6) != first
        info = client.get_circuit_info()
        assert info.status == "BUILT" and len(info.path) >= 3
        assert client.request("https://check.torproject.org/api/ip").json()["IsTor"]
        # That request's connection is still open: its circuit is the active one.
        with open_controller(control_port) as controller:
            carrying = {
                s.circ_id for s in controller.get_streams() if s.status == "SUCCEEDED"
            }
        assert client.get_circuit_info().id in carrying


@network
def test_live_pool_lanes_use_distinct_circuits(live_tor):
    control_port, socks_port = live_tor
    client = TorClient(control_port=control_port, socks_port=socks_port)
    with client.circuit_pool(size=3) as pool:
        pool.build().benchmark(samples=1)
        ips = {lane.exit_ip for lane in pool.circuits if lane.exit_ip}
        assert len(ips) >= 2


@network
def test_live_async(live_tor):
    control_port, socks_port = live_tor

    async def scenario():
        async with TorClientAsync(
            control_port=control_port, socks_port=socks_port
        ) as client:
            ip = await client.get_ip()
            responses = await client.gather_requests(
                ["https://check.torproject.org/api/ip"] * 3
            )
            return ip, responses

    ip, responses = asyncio.run(scenario())
    assert ip
    assert any(r is not None and r.json()["IsTor"] for r in responses)


@network
def test_live_impersonation(live_tor):
    pytest.importorskip("curl_cffi")
    control_port, socks_port = live_tor
    client = TorClient(
        control_port=control_port, socks_port=socks_port, impersonate="chrome"
    )
    assert client.request("https://check.torproject.org/api/ip").json()["IsTor"]
