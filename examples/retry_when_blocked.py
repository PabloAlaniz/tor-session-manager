"""Fetch a page, rotating to another exit when the site blocks the current one.

Usage: python examples/retry_when_blocked.py [url]
"""

import os
import sys

from tor_session_manager import BlockedResponseError, TorClient

# Set it when Tor asks for a control password (the one in examples/docker
# does); leave it unset for cookie authentication.
PASSWORD = os.environ.get("TOR_CONTROL_PASSWORD")


def main() -> None:
    url = sys.argv[1] if len(sys.argv) > 1 else "https://example.com"
    # rotate_headers sends a different browser header profile on each request;
    # rate_limit keeps at least one second between requests to the same host.
    with TorClient(password=PASSWORD, rotate_headers=True, rate_limit=1.0) as client:
        try:
            response = client.request_with_retry(url, max_rotations=3)
        except BlockedResponseError as error:
            print(f"Still blocked after 3 rotations: {error.reason}")
            return
        print(f"{response.status_code} {url} ({len(response.content)} bytes)")


if __name__ == "__main__":
    main()
