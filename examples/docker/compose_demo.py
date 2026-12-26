"""Use a Tor that runs in another container.

The host name and the password come from the environment set in
``docker-compose.yml``.
"""

import os
import time

from tor_session_manager import TorClient


def main() -> None:
    host = os.environ.get("TOR_HOST", "tor")
    client = TorClient(
        control_host=host,
        socks_host=host,
        # The cookie file lives inside the Tor container, so a password it is.
        password=os.environ["TOR_CONTROL_PASSWORD"],
    )

    # Tor needs a moment to connect to the network after the container starts.
    deadline = time.monotonic() + 180
    while not client.is_ready():
        if time.monotonic() > deadline:
            raise SystemExit("Tor did not finish bootstrapping in time.")
        print("Waiting for Tor to bootstrap...")
        time.sleep(3)

    with client:
        before = client.get_ip()
        print(f"Exit IP: {before}")
        print(f"New exit IP: {client.wait_for_new_ip(previous_ip=before)}")


if __name__ == "__main__":
    main()
