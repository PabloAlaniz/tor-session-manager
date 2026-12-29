# Configuring Tor

The library doesn't ship Tor: it controls one that is already running on the same machine. It needs
two ports on `127.0.0.1`:

- the **SOCKS port** (9050 by default), which your traffic goes out through;
- the **control port** (9051 by default), used to ask Tor to rotate, query the state of the
  circuits and choose the exit node. It's disabled by default and you have to enable it.

## Install Tor and enable the control port

Add these two lines to your `torrc` and restart Tor:

```
ControlPort 9051
CookieAuthentication 1
```

**macOS (Homebrew):**

```bash
brew install tor
# The torrc is at /opt/homebrew/etc/tor/torrc (Apple Silicon)
# or at /usr/local/etc/tor/torrc (Intel)
brew services restart tor
```

**Linux (Debian/Ubuntu):**

```bash
sudo apt install tor
# The torrc is at /etc/tor/torrc
sudo systemctl restart tor
```

**Windows:** install the *Expert Bundle* from
[torproject.org](https://www.torproject.org/download/tor/) and edit the `torrc` it uses.

**Tor Browser:** it ships its own Tor, which listens on **9150** (SOCKS) and **9151** (control)
while the browser is open. It's handy for trying things out:

```python
client = TorClient(socks_port=9150, control_port=9151)
```

## Authentication

The control port lets you reconfigure Tor, so it should always require authentication.
The client uses, in this order, whatever Tor offers:

1. no authentication, if Tor doesn't ask for it;
2. password, if you passed one;
3. cookie (`SAFECOOKIE`).

### Cookie (recommended)

With `CookieAuthentication 1`, Tor writes a file with a random key and accepts anyone who can
read it. There's nothing to configure on the client:

```python
client = TorClient()
```

Your user must be able to read that file. On Debian and Ubuntu it belongs to the `debian-tor` user,
so you have to join the group:

```bash
sudo usermod -aG debian-tor "$USER"   # then log in again
```

If it still can't be read, allow group read access in `/etc/tor/torrc`:

```
CookieAuthFileGroupReadable 1
```

Otherwise, the error is `ControlAuthError: Cannot read Tor's auth cookie`.

The library only uses `SAFECOOKIE`, where neither side sends the key. It doesn't use the cleartext
`COOKIE` method.

### Password

Generate the hash and put it in your `torrc`:

```bash
tor --hash-password "your_password"
# prints something like 16:872860B7...EC4C
```

```
ControlPort 9051
HashedControlPassword 16:<the hash it printed>
```

```python
client = TorClient(password="your_password")
```

In the CLI, avoid `--password`: it's visible in the process list. Use `--password-file` or the
`TOR_CONTROL_PASSWORD` variable (see [CLI](./cli.md)).

## Custom ports

```python
client = TorClient(
    control_port=9151,  # Non-standard control port
    socks_port=9150,  # Non-standard SOCKS port
)
```

They have to match `ControlPort` and `SocksPort` in your `torrc`.

## Tor on another host or over a Unix socket

By default `TorClient` connects to `127.0.0.1`. You can change that:

```python
# Tor on another machine or in another container on the same network
client = TorClient(control_host="tor", socks_host="tor", password="...")

# Control port over a Unix socket (torrc: ControlSocket /run/tor/control)
client = TorClient(control_socket="/run/tor/control")
```

- **Both connections are unencrypted.** Against another host, the control port password, the
  commands and your traffic up to Tor cross the network in cleartext. Only use this on a network
  you control (the internal Docker Compose network, a VPN), never over the internet.
- **The cookie is read from the local disk.** With Tor on another machine there's no cookie file to
  read: use a password.
- **The Unix socket is for the control port only.** Traffic still goes to the SOCKS port.
  The permissions on the socket file decide who can control Tor.

## Tor in a container

If Tor runs in Docker and your code runs outside, publish both ports on the local interface only
and use a password, because the cookie file stays inside the container:

```bash
docker run -p 127.0.0.1:9050:9050 -p 127.0.0.1:9051:9051 ...
```

Inside the container Tor has to listen on all interfaces (`SocksPort 0.0.0.0:9050`,
`ControlPort 0.0.0.0:9051`) with `HashedControlPassword`.

## Don't expose the control port

Anyone who reaches the control port and authenticates can change Tor's configuration, including
where your traffic exits. Keep it on `127.0.0.1`, with authentication, and never publish it on a
network interface.

## Tor options the library takes for granted

- **`IsolateSOCKSAuth`** (enabled by default on `SocksPort`): makes connections with different
  SOCKS credentials use different circuits. The [circuit pool](./guides/pool.md) depends on it.
  Don't disable it.
- **`ExitNodes` and `StrictNodes`**: [choosing the exit node](./guides/exit-node.md) changes them
  in the running Tor. The change affects every application using that Tor and lasts until it's
  cleared with `reset_exit_nodes()` or Tor is restarted.

## Verify the installation

```bash
tor-session status
```

It checks the controller, authentication, bootstrap, the SOCKS port and Internet connectivity
separately, and tells you which one fails. From Python:

```python
from tor_session_manager import TorClient

client = TorClient()

if client.is_ready():
    print("✅ Tor is running and ready")
    with client:
        print(f"📍 Your Tor IP: {client.get_ip()}")
else:
    print("❌ Tor is not ready - check your installation")
```

`is_ready()` returns `False` if Tor isn't running or hasn't finished connecting yet, and raises
`ControlAuthError` if it's running but rejects the credentials.

## Logging

To see what the library is doing:

```python
import logging

logging.basicConfig(level=logging.DEBUG)
```

If something doesn't work, continue with [Troubleshooting](./troubleshooting.md).
