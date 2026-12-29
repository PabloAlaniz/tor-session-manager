# How it works

This library acts as a bridge between your Python code and the Tor network:

```
Your code  →  TorClient  →  Tor Proxy (SOCKS5)  →  Internet
                   ↕
             Tor controller
           (circuit rotation)
```

## Components

1. **SOCKS5 proxy** (port 9050): Your HTTP/HTTPS traffic goes through here to exit via Tor
2. **Control port** (port 9051): Lets you send commands to Tor (such as rotating circuits)
3. **TorClient**: Handles authentication and sends signals to the controller, using the library's
   own control client in `tor_session_manager.control`

## Rotation flow

1. A `NEWNYM` signal is sent to Tor's control port
2. Tor uses new circuits, with different relay nodes, for new connections
3. The client discards its HTTP session and opens a new one: connections that were still open
   would stay on the previous circuit, and cookies would link the new identity to the old one
4. It waits `rotate_delay` seconds (2s by default) for the circuit to be established
5. Subsequent requests will use the new circuit → new exit IP

If you use your own HTTP client with `client.proxy_url`, close it and create a new one after
rotating: `NEWNYM` doesn't affect connections that are already open.

## Limitations

- **Tor rate limits**: Tor honors at most one `NEWNYM` every 10 seconds. If you call `rotate()`
  sooner, it waits for the remaining time so the rotation takes effect
- **Speed**: Tor is slower than a direct connection (3+ hops across the network)
- **Same IP possible**: Occasionally you may get the same IP after rotating (although it's unlikely)
