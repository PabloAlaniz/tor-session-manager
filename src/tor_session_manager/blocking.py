"""
Destination-block detection.

Many sites block Tor exit IPs outright — with a 403/429, a Cloudflare
"checking your browser" interstitial, or a CAPTCHA challenge. This module
inspects an HTTP response and reports whether it looks blocked, so the
client can rotate to a fresh exit and retry.

Detection is heuristic by nature (a legitimate 403 can look like a block), so
the markers and statuses are deliberately specific and overridable per call.
"""

import logging
from collections.abc import Container, Iterable
from typing import Any

logger = logging.getLogger(__name__)

# HTTP statuses that commonly indicate a block / challenge / rate limit.
BLOCK_STATUS = {403, 429, 503}

# Text that only an interstitial shows: the page *is* the challenge, whatever
# its status.
INTERSTITIAL_MARKERS = (
    "just a moment...",
    "attention required! | cloudflare",
    "cf-browser-verification",
    "checking your browser before",
)

# Markup of a CAPTCHA widget. A normal page can embed one (a login or contact
# form), so on a successful response these do not mean the request was blocked.
WIDGET_MARKERS = (
    "cf-chl",
    "please verify you are a human",
    "g-recaptcha",
    "h-captcha",
    "captcha-delivery",
)

# Every body marker checked by default.
CHALLENGE_MARKERS = INTERSTITIAL_MARKERS + WIDGET_MARKERS

# How much of the body to scan for markers.
_BODY_SCAN_LIMIT = 20000


def detect_block(
    response: Any,
    markers: Iterable[str] | None = None,
    statuses: Container[int] | None = None,
) -> str | None:
    """
    Return a short reason if ``response`` looks blocked, else None.

    Args:
        response: An ``httpx.Response`` (or any object exposing
            ``status_code``, ``headers`` and ``text``).
        markers: Override for the challenge body markers. Given markers are
            looked for in every response. By default
            ``INTERSTITIAL_MARKERS`` are looked for in every response and
            ``WIDGET_MARKERS`` only in responses that are not a success (2xx),
            since a normal page can embed a CAPTCHA widget.
        statuses: Override for the block HTTP statuses (defaults to
            ``BLOCK_STATUS``).

    Returns:
        A short reason string (e.g. ``"http_403"``, ``"cloudflare_503"``,
        ``"challenge:just a moment..."``, ``"http_429_rate_limited"``,
        ``"cloudflare_challenge"``), or None if the response does not look
        blocked.
    """
    statuses = BLOCK_STATUS if statuses is None else statuses

    status = getattr(response, "status_code", None)
    headers = getattr(response, "headers", {}) or {}
    server = str(headers.get("Server", "")).lower()

    try:
        body = (response.text or "")[:_BODY_SCAN_LIMIT].lower()
    except Exception:  # noqa: BLE001 - body may be unavailable
        body = ""

    # Cloudflare labels its own challenge pages, whatever they look like.
    if str(headers.get("cf-mitigated", "")).lower() == "challenge":
        return "cloudflare_challenge"

    if markers is None:
        success = isinstance(status, int) and 200 <= status < 300
        markers = INTERSTITIAL_MARKERS if success else CHALLENGE_MARKERS
    for marker in markers:
        if marker in body:
            return f"challenge:{marker}"

    if status in statuses:
        if status == 429:
            return "http_429_rate_limited"
        if "cloudflare" in server:
            return f"cloudflare_{status}"
        return f"http_{status}"

    return None
