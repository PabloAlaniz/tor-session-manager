---
layout: home

hero:
  name: Tor Session Manager
  text: Tor sessions and circuit rotation from Python
  tagline: A lightweight library to rotate your exit IP, choose the exit, measure circuits and detect blocking, with sync and async clients.
  actions:
    - theme: brand
      text: Quickstart
      link: /en/quickstart
    - theme: alt
      text: Installation
      link: /en/installation
    - theme: alt
      text: GitHub
      link: https://github.com/PabloAlaniz/tor-session-manager

features:
  - title: Rotation you can verify
    details: "<code>rotate()</code> requests a new identity and discards connections and cookies; <code>wait_for_new_ip()</code> keeps trying until it sees a different IP."
    link: /en/guides/client
  - title: Choose where you exit
    details: Exit by country or by relay, a pool of isolated circuits and selection of the fastest one.
    link: /en/guides/exit-node
  - title: Blocking by the target
    details: Detects challenges and block responses, and retries through another exit.
    link: /en/guides/blocking
  - title: Async
    details: "<code>TorClientAsync</code> for concurrent scraping on top of httpx, with Tor control in asyncio."
    link: /en/guides/async
  - title: Under censorship
    details: Bridges and pluggable transports (obfs4, snowflake, meek, webtunnel) with a Tor launched by the library.
    link: /en/guides/bridges
  - title: Everything through Tor
    details: DNS resolved inside Tor, no direct fallback, and environment variables can't change the route.
    link: /en/routing
---

## What it's for

The library is designed for **legitimate** uses:

- **Ethical web scraping**: rotate IPs while respecting rate limits, on data you're authorized to access.
- **Security research**: test how your applications respond to requests from different locations.
- **Privacy testing**: QA for privacy-focused applications and for VPN or proxy detection systems.
- **Academic research**: study network behavior, censorship patterns or the Tor network.
- **Penetration testing**: authorized security assessments that need IP rotation.

::: warning Disclaimer
Always respect `robots.txt`, terms of service and rate limits. This tool is for legitimate use
only. The author is not responsible for misuse.
:::
