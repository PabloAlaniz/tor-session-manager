"""Launch a managed Tor process and wait for it to bootstrap."""

import logging
import os
import queue
import subprocess
import tempfile
import threading
import time
from collections.abc import Mapping
from typing import IO

from ..exceptions import TorLaunchError

logger = logging.getLogger(__name__)

_BOOTSTRAPPED = "Bootstrapped 100%"


def _torrc(config: Mapping[str, str | list[str]], take_ownership: bool) -> str:
    lines: list[str] = []
    options = dict(config)
    # Bootstrap progress is read from stdout, so Tor must log there.
    logs = options.get("Log", [])
    logs = [logs] if isinstance(logs, str) else list(logs)
    if not any("stdout" in log for log in logs):
        options["Log"] = [*logs, "notice stdout"]
    for key, value in options.items():
        for item in [value] if isinstance(value, str) else value:
            if any(c in f"{key}{item}" for c in "\r\n"):
                raise ValueError(f"torrc option {key!r} contains a line break")
            lines.append(f"{key} {item}")
    if take_ownership:
        lines.append(f"__OwningControllerProcess {os.getpid()}")
    return "\n".join(lines) + "\n"


def _pump(
    stream: IO[str], lines: "queue.Queue[str | None]", done: threading.Event
) -> None:
    """Forward Tor's stdout until ``done``; then only drain it so Tor never blocks."""
    with stream:
        for line in stream:
            if not done.is_set():
                lines.put(line.rstrip("\n"))
    lines.put(None)


def _stop(process: "subprocess.Popen[str]") -> None:
    """Kill a Tor that will not be handed to the caller, and reap it."""
    process.kill()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:  # pragma: no cover - kill is not ignorable
        pass


def launch_tor(
    config: Mapping[str, str | list[str]],
    tor_cmd: str = "tor",
    timeout: float = 90,
    take_ownership: bool = True,
) -> subprocess.Popen[str]:
    """
    Start ``tor`` with ``config`` and return once it has fully bootstrapped.

    Args:
        config: torrc options; a list value repeats the option.
        tor_cmd: The Tor executable.
        timeout: Seconds to wait for "Bootstrapped 100%".
        take_ownership: If True, Tor exits when this process does.

    Returns:
        The running ``subprocess.Popen``.

    Raises:
        TorLaunchError: If Tor cannot start, exits early, or does not bootstrap
            in time. It is also an ``OSError``.
    """
    fd, torrc_path = tempfile.mkstemp(prefix="tor-session-", suffix=".torrc")
    try:
        with os.fdopen(fd, "w") as torrc:
            torrc.write(_torrc(config, take_ownership))
        try:
            process = subprocess.Popen(
                [tor_cmd, "-f", torrc_path],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                errors="replace",
            )
        except OSError as error:
            raise TorLaunchError(f"Cannot start {tor_cmd!r}: {error}") from error
        assert process.stdout is not None
        lines: queue.Queue[str | None] = queue.Queue()
        bootstrapped = threading.Event()
        threading.Thread(
            target=_pump, args=(process.stdout, lines, bootstrapped), daemon=True
        ).start()

        deadline = time.monotonic() + timeout
        problems: list[str] = []
        try:
            while True:
                remaining = deadline - time.monotonic()
                try:
                    line = lines.get(timeout=max(remaining, 0))
                except queue.Empty:
                    raise TorLaunchError(
                        f"Tor did not bootstrap within {timeout}s"
                    ) from None
                if line is None:
                    process.wait()
                    detail = "; ".join(problems[-3:]) or "no error output"
                    raise TorLaunchError(
                        f"Tor exited with code {process.returncode} before "
                        f"bootstrapping: {detail}"
                    )
                logger.debug("tor: %s", line)
                if "[err]" in line or "[warn]" in line:
                    problems.append(line.split("]", 1)[-1].strip())
                if _BOOTSTRAPPED in line:
                    bootstrapped.set()
                    return process
        except BaseException:
            # Nobody gets the process on this path (timeout, early exit, an
            # interrupt while waiting), so it must not outlive the call.
            bootstrapped.set()
            _stop(process)
            raise
    finally:
        try:
            os.unlink(torrc_path)
        except OSError:
            pass
