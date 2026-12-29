# Troubleshooting

## "ControlSocketError: Cannot connect to Tor's control port" / "TorNotReadyError: Tor is not ready"

`rotate()` and the rest of the control operations raise `ControlSocketError` (which is a
`TorConnectionError`) if they can't connect; `with TorClient()` raises `TorNotReadyError`.

**Common causes:**
- Tor isn't running → `brew services start tor` (macOS) or `sudo systemctl start tor` (Linux)
- Control port not enabled → add `ControlPort 9051` to `torrc`
- Firewall blocking the local connection

**Check:**
```bash
# Check whether Tor is running
ps aux | grep tor

# On Linux, check the status
sudo systemctl status tor
```

## "ControlAuthError: Tor rejected authentication" / "Cannot read Tor's auth cookie"

Tor is running but doesn't accept the credentials: the password doesn't match the
`HashedControlPassword` in `torrc`, or your user can't read the cookie file (on Debian and
Ubuntu you have to belong to the `debian-tor` group). Waiting won't fix it, which is why it is
reported as an authentication error and not as "Tor is not ready".

## Tor just started

Tor can take a few seconds to connect to the network. Wait ~10-15 seconds after starting Tor before using the library.

**Check the status:**
```python
from tor_session_manager import TorClient

client = TorClient()
if client.is_ready():
    print("✅ Ready")
else:
    print("❌ Wait a moment and try again")
```

## "IPFetchError: Failed to fetch IP address"

**Causes:**
- Tor isn't routing traffic correctly
- General connectivity problem
- IP checking site blocked

**Solution:**
1. Check that Tor is running
2. Try it manually: `curl --proxy socks5h://127.0.0.1:9050 https://api.ipify.org`
3. If it fails, check the Tor configuration

## Custom ports don't work

If you changed the ports in `torrc`, make sure you restart Tor:

```bash
# macOS
brew services restart tor

# Linux
sudo systemctl restart tor
```

## Rotation doesn't change the IP

Tor has a finite set of exit nodes and may assign you the same one twice in a row. If you need it
to change, use `wait_for_new_ip()`, which rotates until it sees a different IP.

If the IP never changes, check that the requests go out through the library's client
(`client.request()`, `client.get_ip()`). An HTTP client of your own configured with
`client.proxy_url` keeps its connections open on the previous circuit: close it and create a new
one after each `rotate()`.

## Logging for debugging

Enable detailed logs to see what's going on:

```python
import logging

logging.basicConfig(
    level=logging.DEBUG, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
```
