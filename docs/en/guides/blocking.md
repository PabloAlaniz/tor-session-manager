# Block detection and auto-rotation

Many sites block Tor exit IPs (Cloudflare, CAPTCHA, 403/429). `request_with_retry()` detects those
responses and automatically rotates to a new exit until it gets through:

```python
with TorClient() as client:
    # Rotates exits until it gets a non-blocked response (or raises BlockedResponseError)
    response = client.request_with_retry(
        "https://site-that-blocks-tor.com", max_rotations=5
    )
    print(response.status_code)

    # Is the current exit blocked by this site?
    reason = client.is_exit_blocklisted("https://site-that-blocks-tor.com")
    if reason:
        print(f"Exit blocked: {reason}")
```

Detection (`detect_block`) recognizes Cloudflare/CAPTCHA challenges in the body and blocking
statuses (403/429/503). It is a **heuristic** (a legitimate 403 can look like a block), so the
markers and statuses are adjustable.

In a successful response (2xx) only the text typical of an interstitial page counts ("Just a
moment...", "Checking your browser before..."), not a CAPTCHA widget: a login or contact form
includes one without the request being blocked. The widget (`g-recaptcha`, `h-captcha`) does count
when the response is not 2xx. Cloudflare challenge pages are also recognized by the
`cf-mitigated: challenge` header, whatever their status.

If you pass your own `markers`, they are searched for in every response:

```python
response = client.request_with_retry(
    url,
    markers=("access denied", "captcha"),  # your own challenge markers
    statuses={403, 429, 503, 418},  # statuses treated as a block
)
```

When the rotations run out without success, it raises `BlockedResponseError` (with `.reason` and
`.response` to inspect the last attempt).
