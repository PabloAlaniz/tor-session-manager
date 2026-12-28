#!/bin/sh
# Start Tor with the control password given in TOR_CONTROL_PASSWORD.
set -eu

: "${TOR_CONTROL_PASSWORD:?Set TOR_CONTROL_PASSWORD}"

# Tor stores only a hash of the password, never the password itself.
hashed=$(tor --quiet --hash-password "$TOR_CONTROL_PASSWORD" | tail -n 1)

# Listening on 0.0.0.0 is safe only because the ports are reachable just from
# the Compose network and, on the host, from 127.0.0.1 (see docker-compose.yml).
exec tor \
  --SocksPort 0.0.0.0:9050 \
  --ControlPort 0.0.0.0:9051 \
  --HashedControlPassword "$hashed" \
  --DataDirectory /var/lib/tor \
  --Log "notice stdout"
