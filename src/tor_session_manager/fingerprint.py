"""
Request fingerprint management.

Rotating the exit IP is not enough if every request carries the same
``User-Agent`` and header set — that fingerprint identifies the client across
IP changes. This module offers coherent browser header profiles (the UA and
its companion headers match a real browser) and a rotator to cycle through
them.

Note on TLS/JA3: ``httpx`` uses the stdlib ``ssl`` module, so its TLS
handshake (JA3) fingerprint is fixed. Header rotation is the application-level
lever; for the handshake itself, ``TorClient(impersonate=...)`` (the
``[impersonate]`` extra) switches the transport to curl_cffi.
"""

import importlib.util
import random
from collections.abc import Iterable
from dataclasses import dataclass


@dataclass
class HeaderProfile:
    """A coherent set of request headers mimicking a real browser."""

    name: str
    headers: dict[str, str]


# Browser versions the profiles imitate. Raising a number here is all an
# update takes: the headers that depend on it are derived below.
CHROME_VERSION = 159
FIREFOX_VERSION = 162
SAFARI_VERSION = "26.0"

_GREASE_CHARS = (" ", "(", ":", "-", ".", "/", ")", ";", "=", "?", "_")
_GREASE_VERSIONS = ("8", "99", "24")
_BRAND_ORDERS = ((0, 1, 2), (0, 2, 1), (1, 0, 2), (1, 2, 0), (2, 0, 1), (2, 1, 0))


def chrome_brands(version: int) -> str:
    """The ``sec-ch-ua`` value Chrome sends for a major version.

    Chrome adds a made-up brand whose spelling, version and position change
    with every release, so a value copied from one version is wrong for the
    next. This follows the same rule Chromium uses.
    """
    grease = (
        f"Not{_GREASE_CHARS[version % 11]}A{_GREASE_CHARS[(version + 1) % 11]}Brand"
    )
    brands = [
        (grease, _GREASE_VERSIONS[version % 3]),
        ("Chromium", str(version)),
        ("Google Chrome", str(version)),
    ]
    ordered: list[tuple[str, str]] = [("", "")] * 3
    for brand, position in zip(brands, _BRAND_ORDERS[version % 6], strict=True):
        ordered[position] = brand
    return ", ".join(f'"{name}";v="{number}"' for name, number in ordered)


# Coherent profiles: each User-Agent is paired with headers that browser
# actually sends. Do not mix a Chrome UA with Firefox-style headers.
BROWSER_PROFILES: list[HeaderProfile] = [
    HeaderProfile(
        name="chrome-windows",
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                f"(KHTML, like Gecko) Chrome/{CHROME_VERSION}.0.0.0 Safari/537.36"
            ),
            "Accept": (
                "text/html,application/xhtml+xml,application/xml;q=0.9,"
                "image/avif,image/webp,image/apng,*/*;q=0.8,"
                "application/signed-exchange;v=b3;q=0.7"
            ),
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "gzip, deflate, br, zstd",
            "sec-ch-ua": chrome_brands(CHROME_VERSION),
            "sec-ch-ua-mobile": "?0",
            "sec-ch-ua-platform": '"Windows"',
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-User": "?1",
            "Upgrade-Insecure-Requests": "1",
            "Priority": "u=0, i",
        },
    ),
    HeaderProfile(
        name="firefox-linux",
        headers={
            "User-Agent": (
                f"Mozilla/5.0 (X11; Linux x86_64; rv:{FIREFOX_VERSION}.0) "
                f"Gecko/20100101 Firefox/{FIREFOX_VERSION}.0"
            ),
            "Accept": (
                "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
            ),
            "Accept-Language": "en-US,en;q=0.5",
            "Accept-Encoding": "gzip, deflate, br, zstd",
            "Upgrade-Insecure-Requests": "1",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-User": "?1",
            "Priority": "u=0, i",
        },
    ),
    HeaderProfile(
        name="safari-macos",
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                f"AppleWebKit/605.1.15 (KHTML, like Gecko) Version/{SAFARI_VERSION} "
                "Safari/605.1.15"
            ),
            "Accept": (
                "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
            ),
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "gzip, deflate, br",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
        },
    ),
]

# Content codings httpx decodes only when an optional package is installed.
_OPTIONAL_CODINGS = {"br": ("brotli", "brotlicffi"), "zstd": ("zstandard",)}


def decodable_encodings(accept_encoding: str) -> str:
    """Drop the codings of an ``Accept-Encoding`` value that cannot be decoded.

    A browser profile advertises what the browser accepts (``br``, ``zstd``),
    but ``httpx`` decodes those only with ``brotli`` or ``zstandard`` installed.
    Advertising one without its decoder gets back a body nobody can read.
    """
    kept = []
    for coding in (part.strip() for part in accept_encoding.split(",")):
        packages = _OPTIONAL_CODINGS.get(coding.split(";")[0].strip().lower())
        if packages is None or any(
            importlib.util.find_spec(name) is not None for name in packages
        ):
            kept.append(coding)
    return ", ".join(kept)


class HeaderRotator:
    """
    Cycle through browser header profiles.

    Round-robin by default (deterministic and testable). Pass ``shuffle=True``
    (optionally with an ``rng``) to randomize the order once at construction.
    """

    def __init__(
        self,
        profiles: Iterable[HeaderProfile] | None = None,
        shuffle: bool = False,
        rng: random.Random | None = None,
    ) -> None:
        self.profiles: list[HeaderProfile] = list(
            BROWSER_PROFILES if profiles is None else profiles
        )
        if not self.profiles:
            raise ValueError("At least one header profile is required")
        if shuffle:
            (rng or random).shuffle(self.profiles)
        self._index = 0

    def next(self) -> dict[str, str]:
        """Return the next profile's headers (a fresh copy each call).

        ``Accept-Encoding`` keeps only the codings this installation can decode
        (see :func:`decodable_encodings`).
        """
        profile = self.profiles[self._index % len(self.profiles)]
        self._index += 1
        headers = dict(profile.headers)
        if "Accept-Encoding" in headers:
            headers["Accept-Encoding"] = decodable_encodings(headers["Accept-Encoding"])
        return headers

    @property
    def current_name(self) -> str | None:
        """Name of the profile returned by the most recent ``next()``."""
        if self._index == 0:
            return None
        return self.profiles[(self._index - 1) % len(self.profiles)].name
