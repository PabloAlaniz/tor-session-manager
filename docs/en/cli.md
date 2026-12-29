# CLI

Installing the package makes the `tor-session` command available:

```bash
tor-session ip                 # current exit IP
tor-session rotate             # rotates and shows the new IP
tor-session circuit            # relays of the active circuit and exit country
tor-session country            # country of the exit node
tor-session benchmark          # circuit latency + throughput
tor-session status --json      # full snapshot as JSON (for monitoring)
```

Common flags: `--control-port`, `--socks-port`, `--password`, `--password-file` and `--json`
(machine-readable output). If Tor isn't listening on `127.0.0.1`: `--control-host`, `--socks-host`
and `--control-socket PATH` (Unix control socket, instead of host and port).
They are accepted before or after the subcommand: `tor-session --json status` and
`tor-session status --json` are equivalent. Ports must be between 1 and 65535.
Prefer cookie authentication. If you use a password, a value passed with `--password` may be
visible in the shell history or the process list: use `--password-file PATH` (the first line is
read) or the `TOR_CONTROL_PASSWORD` environment variable.

`status` keeps the `version`, `ready`, `ip`, `exit_country`, `num_circuits` and
`health` fields, and adds `checks` and `errors`. Each check uses `ok`, `failed` or `not_checked`:

- `controller`: connection to the control port.
- `authentication`: authentication on the control port; a credentials failure is distinguished from a connection failure.
- `bootstrap`: progress reported by Tor; it must reach 100%.
- `socks`: the local listener responds to the SOCKS5 greeting without authentication.
- `connectivity`: a public checker returns a valid IP through the configured SOCKS port.

`ready` requires all five checks to pass. If SOCKS fails or the bootstrap is incomplete,
public connectivity is left unchecked. The SOCKS path is diagnosed even if
the controller is unavailable. The SOCKS greeting and a valid public IP don't certify
that the proxy is Tor, nor do they guarantee anonymity.

Exit codes: `0` if it's ready, `1` if `ready=false` (or the command fails), `2` for
invalid arguments. Errors in auxiliary fields are reported in `errors` and don't
change readiness on their own. In `--json` mode, runtime errors are
emitted as JSON; argument syntax errors follow argparse's format.
The local diagnostic probes use a 3-second timeout per operation; it isn't
a global limit for `status`: checkers and benchmarks keep their usual timeouts.
`status` makes external queries for connectivity and metrics through the proxy.

Observability example (with `pipefail` to preserve the error from `status`):

```bash
set -o pipefail
tor-session status --json | jq '{ready, checks, ip, errors}'
```
