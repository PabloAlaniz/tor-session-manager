"""Fetch many URLs concurrently through Tor.

Usage: python examples/async_scrape.py [url ...]
"""

import asyncio
import os
import sys

from tor_session_manager import TorClientAsync

# Set it when Tor asks for a control password (the one in examples/docker
# does); leave it unset for cookie authentication.
PASSWORD = os.environ.get("TOR_CONTROL_PASSWORD")

DEFAULT_URLS = [
    "https://example.com",
    "https://www.torproject.org",
    "https://check.torproject.org/api/ip",
    "https://this-host-does-not-exist.invalid",
]


async def main() -> None:
    urls = sys.argv[1:] or DEFAULT_URLS
    async with TorClientAsync(password=PASSWORD, max_concurrency=5) as client:
        print(f"Exit IP: {await client.get_ip()}")
        # With return_exceptions=True a failed URL leaves its exception in its
        # position, so the reason is not lost.
        results = await client.gather_requests(urls, return_exceptions=True)
        for url, result in zip(urls, results, strict=True):
            if isinstance(result, Exception):
                print(f"FAILED {url}: {type(result).__name__}")
            else:
                print(f"{result.status_code} {url}")


if __name__ == "__main__":
    asyncio.run(main())
