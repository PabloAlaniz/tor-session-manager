"""Shared fixtures: a fake Tor control port speaking the real wire protocol."""

import hashlib
import hmac
import secrets
import socket
import threading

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
                for event in self.events_before_reply:
                    conn.sendall(event.encode() + b"\r\n")
                conn.sendall(self._reply(command, state).encode())

    def _reply(self, command, state):
        verb, _, arg = command.partition(" ")
        if verb == "PROTOCOLINFO":
            return (
                "250-PROTOCOLINFO 1\r\n"
                f"250-AUTH METHODS={','.join(self.methods)} "
                f'COOKIEFILE="{self.cookie_file}"\r\n'
                '250-VERSION Tor="0.4.8.13"\r\n250 OK\r\n'
            )
        if verb == "AUTHCHALLENGE":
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
            return "250 OK\r\n"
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
