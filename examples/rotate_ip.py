"""Show the exit IP, rotate, and show the new one.

Needs a local Tor with its control port enabled (see the "Configurar Tor" page
of the documentation), or the one in ``examples/docker``.
"""

import os

from tor_session_manager import TorClient

# Set it when Tor asks for a control password (the one in examples/docker
# does); leave it unset for cookie authentication.
PASSWORD = os.environ.get("TOR_CONTROL_PASSWORD")


def main() -> None:
    with TorClient(password=PASSWORD) as client:
        before = client.get_ip()
        print(f"Exit IP: {before}")

        # rotate() asks for a new identity; wait_for_new_ip() keeps rotating
        # until the IP seen from outside is actually a different one.
        after = client.wait_for_new_ip(previous_ip=before)
        print(f"New exit IP: {after}")

        circuit = client.get_circuit_info()
        hops = " -> ".join(hop.nickname or hop.fingerprint for hop in circuit.path)
        print(f"Circuit {circuit.id}: {hops} (exit in {circuit.exit_country})")


if __name__ == "__main__":
    main()
