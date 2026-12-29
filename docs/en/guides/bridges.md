# Bridges and pluggable transports

When your ISP or country blocks Tor *itself*, normal relays are unreachable. With **bridges**
(unlisted relays) and **pluggable transports** (obfs4, snowflake, meek, webtunnel) the traffic is
obfuscated so it doesn't look like Tor. The library launches a managed Tor with that config:

```python
from tor_session_manager import launch_bridged_tor, TorClient

# You get bridge lines from https://bridges.torproject.org or Telegram @GetBridgesBot
proc = launch_bridged_tor(
    bridges=[
        "obfs4 192.0.2.1:443 0123...CDEF cert=... iat-mode=0",
        "obfs4 192.0.2.2:443 89AB...4567 cert=... iat-mode=0",
    ],
    socks_port=9050,
    control_port=9051,
)

# Now you use the regular TorClient against those ports
with TorClient(control_port=9051, socks_port=9050) as client:
    print(client.get_ip())

proc.terminate()  # shut down the managed Tor when you're done
```

> ⚠️ **Transport binaries:** `obfs4proxy`, `snowflake-client`, etc. do **not** ship with the
> library — they have to be installed and on your `PATH` (or you pass the path with
> `transport_paths={"obfs4": "/path/to/obfs4proxy"}`). If the binary is missing, `BridgeConfigError`
> is raised with a clear message. For a transport the library doesn't know about you have to pass
> its path in `transport_paths`: the name that comes in a bridge line never chooses which binary
> Tor runs.

If Tor doesn't finish starting up (it exits early, or doesn't complete the bootstrap within
`timeout`), `TorLaunchError` is raised and the process is not left running.

`UseBridges`/`Bridge`/`ClientTransportPlugin` are Tor *startup* options (they can't be turned on in
an already running Tor), which is why the supported flow is launching your own Tor. You can also use
`parse_bridge_line()` and `build_bridge_config()` separately if you want to build your own `torrc`.
