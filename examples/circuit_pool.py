"""Keep several circuits open at once and use the fastest one."""

import os

import httpx

from tor_session_manager import TorClient

# Set it when Tor asks for a control password (the one in examples/docker
# does); leave it unset for cookie authentication.
PASSWORD = os.environ.get("TOR_CONTROL_PASSWORD")


def main() -> None:
    with TorClient(password=PASSWORD) as client, client.circuit_pool(size=4) as pool:
        # Each lane is an independent circuit; they are measured in parallel.
        pool.build().benchmark(samples=2)
        for lane in pool.ranked():
            health = lane.health
            latency = (
                f"{health.latency_ms:.0f} ms"
                if health and health.latency_ms is not None
                else "n/a"
            )
            print(f"{lane.name}: exit {lane.exit_ip}, latency {latency}")

        best = pool.pin_fastest()
        if best is None:
            print("No lane could be measured.")
            return
        # A lane is a ready-made client routed through its own circuit.
        response = best.session.get("https://check.torproject.org/api/ip", timeout=30)
        print(f"Fastest lane {best.name} exits through {response.json()['IP']}")

        # Or use its proxy URL with a client of your own.
        with httpx.Client(proxy=best.proxy_url) as own:
            print(own.get("https://check.torproject.org/api/ip").json())


if __name__ == "__main__":
    main()
