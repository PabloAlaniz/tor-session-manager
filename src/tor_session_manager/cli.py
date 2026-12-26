"""
Command-line interface for tor-session-manager.

Usage::

    tor-session ip
    tor-session rotate
    tor-session circuit
    tor-session country
    tor-session benchmark
    tor-session status --json
"""

import argparse
import json
import os
import sys
from collections.abc import Callable
from typing import Any

from . import __version__
from .client import TorClient
from .diagnostics import collect_diagnostics, error_message
from .exceptions import TorSessionError

PASSWORD_ENV = "TOR_CONTROL_PASSWORD"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tor-session",
        description="Manage Tor sessions and rotate circuits from the shell.",
    )
    _add_common_arguments(parser)

    sub = parser.add_subparsers(dest="command", required=True)
    commands = {
        "ip": "Print the current public exit IP.",
        "rotate": "Rotate the circuit and print the new IP.",
        "circuit": "Print info about the active circuit.",
        "country": "Print the exit relay's country code.",
        "benchmark": "Benchmark the current circuit.",
        "status": (
            "Check controller, authentication, bootstrap, and proxy connectivity."
        ),
    }
    for command, help_text in commands.items():
        command_parser = sub.add_parser(command, help=help_text)
        # Suppressed subparser defaults preserve values supplied before the
        # command, while still accepting the same options after it.
        _add_common_arguments(command_parser, suppress_defaults=True)
    return parser


def _port(value: str) -> int:
    try:
        port = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(
            "port must be an integer from 1 to 65535"
        ) from None
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("port must be an integer from 1 to 65535")
    return port


def _add_common_arguments(
    parser: argparse.ArgumentParser, suppress_defaults: bool = False
) -> None:
    def default(value: Any) -> Any:
        return argparse.SUPPRESS if suppress_defaults else value

    parser.add_argument(
        "--version", action="version", version=f"tor-session {__version__}"
    )
    parser.add_argument(
        "--control-port", type=_port, default=default(TorClient.DEFAULT_CONTROL_PORT)
    )
    parser.add_argument(
        "--socks-port", type=_port, default=default(TorClient.DEFAULT_SOCKS_PORT)
    )
    parser.add_argument(
        "--control-host",
        default=default("127.0.0.1"),
        metavar="HOST",
        help="Host of the control port (default: 127.0.0.1).",
    )
    parser.add_argument(
        "--socks-host",
        default=default("127.0.0.1"),
        metavar="HOST",
        help="Host of the SOCKS port (default: 127.0.0.1).",
    )
    parser.add_argument(
        "--control-socket",
        default=default(None),
        metavar="PATH",
        help="Control Unix socket; used instead of the control host and port.",
    )
    parser.add_argument(
        "--password",
        default=default(None),
        help=(
            "Control port password. Visible to other users in the process "
            f"list: prefer --password-file or the {PASSWORD_ENV} variable."
        ),
    )
    parser.add_argument(
        "--password-file",
        default=default(None),
        metavar="PATH",
        help="Read the control port password from the first line of PATH.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        default=default(False),
        help="Emit machine-readable JSON output.",
    )


def _emit(payload: dict[str, Any], as_json: bool, human: str) -> None:
    if as_json:
        print(json.dumps(payload))
    else:
        print(human)


def _cmd_ip(client: TorClient, as_json: bool) -> int:
    ip = client.get_ip()
    _emit({"ip": ip}, as_json, ip)
    return 0


def _cmd_rotate(client: TorClient, as_json: bool) -> int:
    ip = client.wait_for_new_ip()
    _emit({"ip": ip}, as_json, ip)
    return 0


def _cmd_circuit(client: TorClient, as_json: bool) -> int:
    info = client.get_circuit_info()
    if as_json:
        print(json.dumps(info.as_dict()))
    else:
        hops = " -> ".join(r.nickname or r.fingerprint for r in info.path)
        print(f"Circuit {info.id} [{info.status}] {hops} (exit: {info.exit_country})")
    return 0


def _cmd_country(client: TorClient, as_json: bool) -> int:
    country = client.get_exit_country()
    _emit({"exit_country": country}, as_json, country or "unknown")
    return 0


def _cmd_benchmark(client: TorClient, as_json: bool) -> int:
    health = client.benchmark()
    if as_json:
        print(json.dumps(health.as_dict()))
    else:
        lat = f"{health.latency_ms:.0f} ms" if health.latency_ms is not None else "n/a"
        thr = (
            f"{health.throughput_kbps:.0f} KB/s"
            if health.throughput_kbps is not None
            else "n/a"
        )
        print(f"latency: {lat} | throughput: {thr}")
    return 0


def _cmd_status(client: TorClient, as_json: bool) -> int:
    snapshot: dict[str, Any] = {
        "version": __version__,
        **collect_diagnostics(client),
        "exit_country": None,
        "num_circuits": None,
        "health": None,
        "errors": {},
    }
    if snapshot["ready"]:
        details: dict[str, Callable[[], Any]] = {
            "exit_country": client.get_exit_country,
            "num_circuits": lambda: len(client.list_circuits()),
            "health": lambda: client.benchmark().as_dict(),
        }
        for field, fetch in details.items():
            try:
                snapshot[field] = fetch()
            except Exception as error:
                snapshot["errors"][field] = error_message(error, client.password)
        if snapshot["health"] is not None and not snapshot["health"]["ok"]:
            snapshot["errors"]["health"] = "No benchmark metric could be measured."

    if as_json:
        print(json.dumps(snapshot))
    else:
        print(f"ready: {snapshot['ready']}")
        for name, check in snapshot["checks"].items():
            detail = check.get("message", "")
            progress = check.get("progress")
            if progress is not None:
                detail = f"{progress}% {detail}".strip()
            suffix = f" ({detail})" if detail else ""
            print(f"{name}: {check['status']}{suffix}")
        print(f"ip: {snapshot['ip']}")
        print(f"exit_country: {snapshot['exit_country']}")
        print(f"num_circuits: {snapshot['num_circuits']}")
        for field, detail_error in snapshot["errors"].items():
            print(f"{field} error: {detail_error}")
    return 0 if snapshot["ready"] else 1


_COMMANDS = {
    "ip": _cmd_ip,
    "rotate": _cmd_rotate,
    "circuit": _cmd_circuit,
    "country": _cmd_country,
    "benchmark": _cmd_benchmark,
    "status": _cmd_status,
}


def _password(args: argparse.Namespace, parser: argparse.ArgumentParser) -> str | None:
    """The control password: --password, --password-file, then the environment."""
    if args.password is not None and args.password_file is not None:
        parser.error("--password and --password-file are mutually exclusive")
    if args.password is not None:
        return str(args.password)
    if args.password_file is not None:
        try:
            with open(args.password_file, encoding="utf-8") as password_file:
                return password_file.readline().rstrip("\r\n")
        except OSError as error:
            parser.error(f"cannot read --password-file: {error}")
    return os.environ.get(PASSWORD_ENV) or None


def main(argv: list[str] | None = None) -> int:
    """Run the ``tor-session`` command line and return its exit status."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    password = _password(args, parser)

    client = TorClient(
        control_port=args.control_port,
        socks_port=args.socks_port,
        password=password,
        control_host=args.control_host,
        socks_host=args.socks_host,
        control_socket=args.control_socket,
    )
    try:
        return _COMMANDS[args.command](client, args.json)
    except TorSessionError as error:
        message = error_message(error, password)
        if args.json:
            print(json.dumps({"error": message}))
        else:
            print(f"error: {message}", file=sys.stderr)
        return 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
