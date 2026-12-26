"""Leave through a chosen country for one block of requests.

Usage: python examples/pinned_exit.py [country code]   (default: de)
"""

import os
import sys

from tor_session_manager import TorClient, TorSessionError

# Set it when Tor asks for a control password (the one in examples/docker
# does); leave it unset for cookie authentication.
PASSWORD = os.environ.get("TOR_CONTROL_PASSWORD")


def main() -> None:
    country = sys.argv[1] if len(sys.argv) > 1 else "de"
    with TorClient(password=PASSWORD) as client:
        print(f"Exit IP without a pin: {client.get_ip()}")
        try:
            # Inside the block every new circuit exits through `country`. On the
            # way out, Tor gets back whatever exit setting it had before.
            with client.pinned_exit(countries=[country]):
                response = client.request("https://check.torproject.org/api/ip")
                print(f"Exit IP pinned to {country}: {response.json()['IP']}")
                print(f"Exit country reported by Tor: {client.get_exit_country()}")
        except TorSessionError as error:
            print(f"Could not use an exit in {country}: {error}")


if __name__ == "__main__":
    main()
