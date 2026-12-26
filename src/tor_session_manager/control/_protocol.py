"""
Tor control protocol, without I/O.

Parses replies and builds commands for the subset of the control protocol this
library uses (control-spec.txt): PROTOCOLINFO, AUTHCHALLENGE, AUTHENTICATE,
GETINFO, SIGNAL, SETCONF and RESETCONF.

Each operation is a generator ("flow") that yields command lines and receives
the parsed :class:`Reply` for each one. The sync and async controllers only
move bytes; both drive the same flows, so the protocol logic exists once.
"""

import base64
import binascii
import hashlib
import hmac
import re
import secrets
from collections.abc import Callable, Generator, Iterable, Mapping
from dataclasses import dataclass, field

from ..exceptions import ControlAuthError, ControlReplyError, ControlSocketError

MAX_LINE = 64 * 1024
# Upper bound for everything read while waiting for one reply (events included).
MAX_REPLY = 32 * 1024 * 1024

_SERVER_KEY = b"Tor safe cookie authentication server-to-controller hash"
_CLIENT_KEY = b"Tor safe cookie authentication controller-to-server hash"
_KV_RE = re.compile(r'([A-Za-z0-9_]+)=("(?:[^"\\]|\\.)*"|\S*)')
_FINGERPRINT_RE = re.compile(r"[0-9A-Fa-f]{40}")
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", '"': '"', "'": "'"}


@dataclass(slots=True)
class ReplyLine:
    """One line of a reply; ``data`` holds the body of a ``+`` data line."""

    code: str
    divider: str
    text: str
    data: str | None = None


@dataclass(slots=True)
class Reply:
    """A complete reply: every line up to the one with a space divider."""

    lines: list[ReplyLine] = field(default_factory=list)

    @property
    def code(self) -> str:
        return self.lines[-1].code

    @property
    def ok(self) -> bool:
        return self.code.startswith("2")

    @property
    def is_event(self) -> bool:
        """Asynchronous event (6xx), not an answer to a command."""
        return self.code.startswith("6")

    @property
    def message(self) -> str:
        return " ".join(line.text for line in self.lines)


class ReplyParser:
    """Turns raw lines (without CRLF) into :class:`Reply` objects."""

    def __init__(self) -> None:
        self._lines: list[ReplyLine] = []
        self._data: list[str] | None = None

    def feed(self, raw: str) -> Reply | None:
        """Consume one line; return a Reply once one is complete."""
        if self._data is not None:
            if raw == ".":
                self._lines[-1].data = "\n".join(self._data)
                self._data = None
            else:
                self._data.append(raw[1:] if raw.startswith("..") else raw)
            return None

        if len(raw) < 4 or not raw[:3].isdigit() or raw[3] not in " -+":
            raise ControlSocketError(
                f"Malformed control reply {raw[:40]!r}: is this a Tor control port?"
            )
        line = ReplyLine(code=raw[:3], divider=raw[3], text=raw[4:])
        self._lines.append(line)
        if line.divider == "+":
            self._data = []
        elif line.divider == " ":
            reply, self._lines = Reply(self._lines), []
            return reply
        return None


def decode_line(raw: bytes) -> str:
    """Decode a received line, rejecting oversized or unterminated ones."""
    if not raw:
        raise ControlSocketError("Tor closed the control connection")
    if not raw.endswith(b"\n"):
        raise ControlSocketError("Control reply line too long or truncated")
    return raw.rstrip(b"\r\n").decode("utf-8", errors="replace")


# -- value helpers ------------------------------------------------------------


def quote(value: str) -> str:
    """Quote a value as a control-protocol QuotedString."""
    if any(c in value for c in "\r\n"):
        raise ValueError("Control values cannot contain line breaks")
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def unquote(value: str) -> str:
    if len(value) < 2 or not (value.startswith('"') and value.endswith('"')):
        return value
    out: list[str] = []
    chars = iter(value[1:-1])
    for char in chars:
        if char == "\\":
            escaped = next(chars, "")
            out.append(_ESCAPES.get(escaped, escaped))
        else:
            out.append(char)
    return "".join(out)


def parse_kv(text: str) -> dict[str, str]:
    """``KEY=VALUE`` pairs (values may be quoted) found in ``text``."""
    return {key: unquote(value) for key, value in _KV_RE.findall(text)}


def _keyword(key: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_/.\-:]+", key):
        raise ValueError(f"Invalid control keyword: {key!r}")
    return key


def expect_ok(reply: Reply, command: str) -> Reply:
    if not reply.ok:
        verb = command.split(" ", 1)[0]
        raise ControlReplyError(f"{verb} failed: {reply.message}", code=reply.code)
    return reply


# -- parsed objects -----------------------------------------------------------


@dataclass(slots=True)
class CircuitStatus:
    """A circuit from ``GETINFO circuit-status`` (attributes match stem's)."""

    id: str
    status: str
    path: list[tuple[str, str | None]]
    purpose: str | None = None
    build_flags: tuple[str, ...] | None = None
    created: str | None = None


@dataclass(slots=True)
class RelayStatus:
    """A relay's consensus entry from ``GETINFO ns/id/...``."""

    fingerprint: str
    nickname: str
    address: str
    or_port: int


@dataclass(slots=True)
class StreamStatus:
    """A stream from ``GETINFO stream-status``: which circuit carries it."""

    id: str
    status: str
    circ_id: str
    target: str


def parse_stream_line(line: str) -> StreamStatus:
    parts = line.split()
    if len(parts) < 4:
        raise ControlSocketError(f"Malformed stream-status line: {line!r}")
    return StreamStatus(id=parts[0], status=parts[1], circ_id=parts[2], target=parts[3])


def _parse_hop(token: str) -> tuple[str, str | None]:
    token = token.removeprefix("$")
    for sep in ("~", "="):
        if sep in token:
            fingerprint, nickname = token.split(sep, 1)
            return fingerprint, nickname
    if _FINGERPRINT_RE.fullmatch(token):
        return token, None
    return "", token  # very old Tor: nickname only


def parse_circuit_line(line: str) -> CircuitStatus:
    parts = line.split()
    if len(parts) < 2:
        raise ControlSocketError(f"Malformed circuit-status line: {line!r}")
    circ_id, status, rest = parts[0], parts[1], parts[2:]
    path: list[tuple[str, str | None]] = []
    # The path is optional (absent while LAUNCHED); attributes are KEY=VALUE.
    if rest and (rest[0].startswith("$") or "=" not in rest[0]):
        path = [_parse_hop(hop) for hop in rest[0].split(",")]
        rest = rest[1:]
    attrs = parse_kv(" ".join(rest))
    flags = attrs.get("BUILD_FLAGS")
    return CircuitStatus(
        id=circ_id,
        status=status,
        path=path,
        purpose=attrs.get("PURPOSE"),
        build_flags=tuple(flags.split(",")) if flags else None,
        created=attrs.get("TIME_CREATED"),
    )


def parse_router_status(text: str) -> RelayStatus:
    for line in text.splitlines():
        parts = line.split()
        if parts and parts[0] == "r" and len(parts) >= 8:
            # r nickname identity digest date time address orport dirport
            identity = parts[2] + "=" * (-len(parts[2]) % 4)
            try:
                fingerprint = base64.b64decode(identity).hex().upper()
            except (binascii.Error, ValueError):
                fingerprint = ""
            if not (parts[7].isascii() and parts[7].isdigit()):
                raise ControlSocketError(f"Malformed router status line: {line!r}")
            return RelayStatus(
                fingerprint=fingerprint,
                nickname=parts[1],
                address=parts[6],
                or_port=int(parts[7]),
            )
    raise ControlSocketError("Router status entry has no 'r' line")


# -- flows ----------------------------------------------------------------------


def _read_cookie(path: str) -> bytes:
    try:
        with open(path, "rb") as cookie_file:
            cookie = cookie_file.read(64)
    except OSError as error:
        raise ControlAuthError(
            f"Cannot read Tor's auth cookie {path!r}: {error}"
        ) from error
    if len(cookie) != 32:
        raise ControlAuthError(f"Auth cookie {path!r} is not 32 bytes")
    return cookie


def authenticate(
    password: str | None = None,
    read_cookie: Callable[[str], bytes] = _read_cookie,
) -> Generator[str, Reply, None]:
    """PROTOCOLINFO, then the best method Tor offers (NULL, password, cookie).

    Cookie authentication is SAFECOOKIE only: both sides prove they know the
    cookie without sending it. The plain COOKIE method would hand the cookie
    to whatever is listening on the port, so it is never used.
    """
    reply = expect_ok((yield "PROTOCOLINFO 1"), "PROTOCOLINFO")
    methods: set[str] = set()
    cookie_file = None
    for line in reply.lines:
        if line.text.startswith("AUTH "):
            attrs = parse_kv(line.text)
            methods = set(filter(None, attrs.get("METHODS", "").split(",")))
            cookie_file = attrs.get("COOKIEFILE")

    if "NULL" in methods:
        command = "AUTHENTICATE"
    elif password is not None and "HASHEDPASSWORD" in methods:
        command = "AUTHENTICATE " + quote(password)
    elif "SAFECOOKIE" in methods and cookie_file:
        cookie = read_cookie(cookie_file)
        client_nonce = secrets.token_bytes(32)
        reply = yield f"AUTHCHALLENGE SAFECOOKIE {client_nonce.hex()}"
        if not reply.ok:
            raise ControlAuthError(f"AUTHCHALLENGE failed: {reply.message}")
        attrs = parse_kv(reply.lines[0].text)
        try:
            server_hash = bytes.fromhex(attrs["SERVERHASH"])
            server_nonce = bytes.fromhex(attrs["SERVERNONCE"])
        except (KeyError, ValueError) as error:
            raise ControlAuthError("Malformed AUTHCHALLENGE reply") from error
        message = cookie + client_nonce + server_nonce
        expected = hmac.new(_SERVER_KEY, message, hashlib.sha256).digest()
        if not hmac.compare_digest(server_hash, expected):
            raise ControlAuthError(
                "Tor's SAFECOOKIE proof does not match the cookie file; "
                "refusing to authenticate"
            )
        command = (
            "AUTHENTICATE " + hmac.new(_CLIENT_KEY, message, hashlib.sha256).hexdigest()
        )
    elif "HASHEDPASSWORD" in methods:
        raise ControlAuthError("Tor's control port requires a password")
    elif "COOKIE" in methods:
        raise ControlAuthError(
            "The control port offers cookie authentication without SAFECOOKIE; "
            "refusing to send the cookie in the clear"
        )
    else:
        offered = ", ".join(sorted(methods)) or "none"
        raise ControlAuthError(f"No supported authentication method ({offered})")

    reply = yield command
    if not reply.ok:
        raise ControlAuthError(f"Tor rejected authentication: {reply.message}")


def get_info(key: str) -> Generator[str, Reply, str]:
    command = f"GETINFO {_keyword(key)}"
    reply = expect_ok((yield command), command)
    prefix = f"{key}="
    for line in reply.lines:
        if line.text.startswith(prefix):
            return line.data if line.data is not None else line.text[len(prefix) :]
    raise ControlSocketError(f"GETINFO reply has no value for {key!r}")


def signal(name: str) -> Generator[str, Reply, None]:
    command = f"SIGNAL {_keyword(str(name))}"
    expect_ok((yield command), command)


def set_options(
    options: Mapping[str, str | Iterable[str]],
) -> Generator[str, Reply, None]:
    """One SETCONF for every option: Tor applies all of them or none."""
    if not options:
        raise ValueError("set_options needs at least one option")
    pairs: list[str] = []
    for key, value in options.items():
        key = _keyword(key)
        values = [value] if isinstance(value, str) else list(value)
        pairs.extend(f"{key}={quote(v)}" for v in values)
        if not values:
            pairs.append(key)
    command = "SETCONF " + " ".join(pairs)
    expect_ok((yield command), command)


def set_conf(key: str, value: str | Iterable[str]) -> Generator[str, Reply, None]:
    return set_options({key: value})


def reset_conf(*keys: str) -> Generator[str, Reply, None]:
    if not keys:
        raise ValueError("reset_conf needs at least one key")
    command = "RESETCONF " + " ".join(_keyword(k) for k in keys)
    expect_ok((yield command), command)


def get_conf(key: str) -> Generator[str, Reply, list[str]]:
    """The values an option is set to; an empty list when it is at its default."""
    key = _keyword(key)
    command = f"GETCONF {key}"
    reply = expect_ok((yield command), command)
    values: list[str] = []
    for line in reply.lines:
        name, found, value = line.text.partition("=")
        # An option at its default comes back bare or with an empty value.
        if found and value and name.lower() == key.lower():
            values.append(unquote(value) if value.startswith('"') else value)
    return values


def get_streams() -> Generator[str, Reply, list[StreamStatus]]:
    text = yield from get_info("stream-status")
    return [parse_stream_line(line) for line in text.splitlines() if line.strip()]


def get_circuits() -> Generator[str, Reply, list[CircuitStatus]]:
    text = yield from get_info("circuit-status")
    return [parse_circuit_line(line) for line in text.splitlines() if line.strip()]


def get_network_status(fingerprint: str) -> Generator[str, Reply, RelayStatus]:
    fingerprint = fingerprint.removeprefix("$")
    if not _FINGERPRINT_RE.fullmatch(fingerprint):
        raise ValueError(f"Invalid relay fingerprint: {fingerprint!r}")
    text = yield from get_info(f"ns/id/{fingerprint}")
    return parse_router_status(text)
