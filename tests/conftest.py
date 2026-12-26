"""Shared fixtures: a fake Tor control port speaking the real wire protocol."""

import hashlib
import hmac
import re
import secrets
import socket
import threading
import time

import pytest

SERVER_KEY = b"Tor safe cookie authentication server-to-controller hash"
CLIENT_KEY = b"Tor safe cookie authentication controller-to-server hash"


class FakeTor:
    """
    A scripted control-port server on localhost.

    It implements just enough of control-spec.txt for the client: PROTOCOLINFO,
    AUTHCHALLENGE, AUTHENTICATE (NULL, HASHEDPASSWORD, COOKIE, SAFECOOKIE),
    GETINFO, SIGNAL, SETCONF and RESETCONF. Every command is recorded.
    """

    def __init__(self, tmp_path, methods=("NULL",), password=None):
        self.methods = list(methods)
        self.password = password
        self.cookie = secrets.token_bytes(32)
        self.cookie_file = tmp_path / "control_auth_cookie"
        self.cookie_file.write_bytes(self.cookie)
        self.info = {
            "status/bootstrap-phase": (
                'NOTICE BOOTSTRAP PROGRESS=100 TAG=done SUMMARY="Done"'
            ),
            "version": "0.4.8.13",
        }
        self.commands: list[str] = []
        self.events_before_reply: list[str] = []
        self.tamper_server_hash = False
        self.raw_reply: bytes | None = None
        self.conf_error: str | None = None
        self.conf: dict[str, list[str]] = {}
        self.delays: dict[str, float] = {}
        self.challenge_reply: str | None = None
        self._server = socket.socket()
        self._server.bind(("127.0.0.1", 0))
        self._server.listen(8)
        self.port = self._server.getsockname()[1]
        self._stop = False
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    # -- server ---------------------------------------------------------------

    def _serve(self):
        while not self._stop:
            try:
                conn, _ = self._server.accept()
            except OSError:
                return
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    def _handle(self, conn):
        state = {"authed": False, "nonce": None}
        with conn, conn.makefile("rb") as reader:
            for raw in reader:
                command = raw.decode().rstrip("\r\n")
                self.commands.append(command)
                if self.raw_reply is not None:
                    conn.sendall(self.raw_reply)
                    return
                if command in self.delays:
                    time.sleep(self.delays[command])
                for event in self.events_before_reply:
                    conn.sendall(event.encode() + b"\r\n")
                conn.sendall(self._reply(command, state).encode())

    def _reply(self, command, state):
        verb, _, arg = command.partition(" ")
        if verb == "PROTOCOLINFO":
            # Tor sends the path as a quoted string, backslashes escaped
            # (they are the path separator on Windows).
            cookie_file = str(self.cookie_file).replace("\\", "\\\\")
            return (
                "250-PROTOCOLINFO 1\r\n"
                f"250-AUTH METHODS={','.join(self.methods)} "
                f'COOKIEFILE="{cookie_file}"\r\n'
                '250-VERSION Tor="0.4.8.13"\r\n250 OK\r\n'
            )
        if verb == "AUTHCHALLENGE":
            if self.challenge_reply is not None:
                return self.challenge_reply + "\r\n"
            client_nonce = bytes.fromhex(arg.split()[1])
            server_nonce = secrets.token_bytes(32)
            message = self.cookie + client_nonce + server_nonce
            server_hash = hmac.new(SERVER_KEY, message, hashlib.sha256).digest()
            if self.tamper_server_hash:
                server_hash = bytes(32)
            state["nonce"] = message
            return (
                f"250 AUTHCHALLENGE SERVERHASH={server_hash.hex()} "
                f"SERVERNONCE={server_nonce.hex()}\r\n"
            )
        if verb == "AUTHENTICATE":
            if self._accepts(arg, state):
                state["authed"] = True
                return "250 OK\r\n"
            return "515 Authentication failed: bad credentials\r\n"
        if not state["authed"]:
            return "514 Authentication required.\r\n"
        if verb == "GETINFO":
            if arg not in self.info:
                return f'552 Unrecognized key "{arg}"\r\n'
            value = self.info[arg]
            if "\n" in value:
                body = "\r\n".join(
                    "." + line if line.startswith(".") else line
                    for line in value.split("\n")
                )
                return f"250+{arg}=\r\n{body}\r\n.\r\n250 OK\r\n"
            return f"250-{arg}={value}\r\n250 OK\r\n"
        if verb == "SIGNAL":
            if arg not in {"NEWNYM", "RELOAD", "HUP"}:
                return f'552 Unrecognized signal code "{arg}"\r\n'
            return "250 OK\r\n"
        if verb in {"SETCONF", "RESETCONF"}:
            if self.conf_error:
                return f"552 {self.conf_error}\r\n"
            settings: dict[str, list[str]] = {}
            for key, value in re.findall(r'(\w+)(?:="((?:[^"\\]|\\.)*)")?', arg):
                settings.setdefault(key, [])
                if f'{key}="' in arg and verb == "SETCONF":
                    settings[key].append(value)
            for key, values in settings.items():
                if values:
                    self.conf[key] = values
                else:
                    self.conf.pop(key, None)
            return "250 OK\r\n"
        if verb == "GETCONF":
            values = self.conf.get(arg, [])
            if not values:
                return f"250 {arg}\r\n"
            lines = [f"250-{arg}={value}" for value in values]
            lines[-1] = lines[-1].replace("250-", "250 ", 1)
            return "\r\n".join(lines) + "\r\n"
        return f'510 Unrecognized command "{verb}"\r\n'

    def _accepts(self, arg, state):
        if "NULL" in self.methods:
            return True
        if arg.startswith('"') and self.password is not None:
            escaped = self.password.replace("\\", "\\\\").replace('"', '\\"')
            return arg == '"' + escaped + '"'
        if state["nonce"] is not None:
            expected = hmac.new(CLIENT_KEY, state["nonce"], hashlib.sha256).hexdigest()
            return arg.lower() == expected
        return arg.lower() == self.cookie.hex()

    def close(self):
        self._stop = True
        self._server.close()


@pytest.fixture
def fake_tor(tmp_path):
    servers = []

    def make(**kwargs):
        server = FakeTor(tmp_path, **kwargs)
        servers.append(server)
        return server

    yield make
    for server in servers:
        server.close()


class FakeSocks:
    """
    A SOCKS5 proxy on localhost that records every CONNECT and then plays the
    destination HTTP server itself, so routing can be checked end to end
    without the network.

    ``connects`` holds one dict per tunnel: ``atyp`` (1 IPv4, 3 domain name,
    4 IPv6), ``host``, ``port`` and the ``username``/``password`` the client
    sent (None without SOCKS auth). ``requests`` holds each HTTP request head.
    ``respond(host, path)`` returns the raw HTTP response for a request.
    """

    def __init__(self, respond=None):
        self.connects: list[dict] = []
        self.requests: list[dict] = []
        self.respond = respond or (lambda host, path: _http(200, b"ok"))
        self._server = socket.socket()
        self._server.bind(("127.0.0.1", 0))
        self._server.listen(32)
        self.port = self._server.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                conn, _ = self._server.accept()
            except OSError:
                return
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    @staticmethod
    def _read(conn, n):
        data = b""
        while len(data) < n:
            chunk = conn.recv(n - len(data))
            if not chunk:
                raise ConnectionError("client closed")
            data += chunk
        return data

    def _handle(self, conn):
        with conn:
            try:
                self._tunnel(conn)
            except (ConnectionError, OSError):
                pass

    def _tunnel(self, conn):
        _, nmethods = self._read(conn, 2)
        methods = self._read(conn, nmethods)
        record = {"username": None, "password": None}
        if 2 in methods:
            conn.sendall(b"\x05\x02")
            _, ulen = self._read(conn, 2)
            record["username"] = self._read(conn, ulen).decode()
            (plen,) = self._read(conn, 1)
            record["password"] = self._read(conn, plen).decode()
            conn.sendall(b"\x01\x00")
        else:
            conn.sendall(b"\x05\x00")
        _, _, _, atyp = self._read(conn, 4)
        if atyp == 1:
            host = socket.inet_ntoa(self._read(conn, 4))
        elif atyp == 3:
            (length,) = self._read(conn, 1)
            host = self._read(conn, length).decode()
        else:
            host = socket.inet_ntop(socket.AF_INET6, self._read(conn, 16))
        port = int.from_bytes(self._read(conn, 2), "big")
        record.update(atyp=atyp, host=host, port=port)
        self.connects.append(record)
        conn.sendall(b"\x05\x00\x00\x01\x00\x00\x00\x00\x00\x00")
        if port == 443:
            return  # no TLS here: the tunnel request is what the tests check

        with conn.makefile("rb") as reader:
            while True:
                request_line = reader.readline().decode().strip()
                if not request_line:
                    return
                headers = {}
                for raw in iter(reader.readline, b"\r\n"):
                    if not raw:
                        return
                    name, _, value = raw.decode().partition(":")
                    headers[name.strip().lower()] = value.strip()
                length = int(headers.get("content-length", 0) or 0)
                body = reader.read(length) if length else b""
                _, path, _ = request_line.split(" ", 2)
                self.requests.append(
                    {
                        "host": host,
                        "line": request_line,
                        "headers": headers,
                        "body": body,
                    }
                )
                conn.sendall(self.respond(host, path))

    def close(self):
        self._server.close()


def _http(status, body=b"", headers=None):
    reason = {200: "OK", 302: "Found", 403: "Forbidden", 404: "Not Found"}
    lines = [f"HTTP/1.1 {status} {reason.get(status, 'X')}"]
    merged = {"Content-Length": str(len(body)), **(headers or {})}
    lines += [f"{name}: {value}" for name, value in merged.items()]
    return ("\r\n".join(lines) + "\r\n\r\n").encode() + body


@pytest.fixture
def http_response():
    return _http


@pytest.fixture
def fake_socks():
    servers = []

    def make(respond=None):
        server = FakeSocks(respond)
        servers.append(server)
        return server

    yield make
    for server in servers:
        server.close()


# -- routing policy fixtures ------------------------------------------------


@pytest.fixture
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


@pytest.fixture
def unused_tcp_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]
