# Async client

For parallel scraping there is an async client, `TorClientAsync`, included in the base install:

```python
import asyncio
from tor_session_manager import TorClientAsync


async def main():
    async with TorClientAsync(max_concurrency=10) as client:
        print(await client.get_ip())

        # Download many URLs concurrently (bounded by max_concurrency)
        urls = ["https://httpbin.org/get"] * 50
        responses = await client.gather_requests(urls)
        ok = [r for r in responses if r is not None]
        print(f"{len(ok)}/{len(urls)} OK")

        # The rest of the API is the sync client's, with await
        await client.rotate()
        print(await client.get_exit_country())


asyncio.run(main())
```

Requests go through an `httpx.AsyncClient` routed through Tor and return `httpx.Response`, just
like the sync client. Control (rotate, exit selection) uses the library's own asyncio control
client, with no threads.

## URLs that fail

Each URL that fails in `gather_requests` is left as `None` in its position, without aborting the
batch. To find out why it failed, pass `return_exceptions=True`: that position then holds the
exception.

```python
results = await client.gather_requests(urls, return_exceptions=True)
for url, result in zip(urls, results):
    if isinstance(result, Exception):
        print(f"{url}: {result!r}")
```

## Differences from the sync client

`TorClientAsync` has the same methods as `TorClient`, with `await`: rotation,
`wait_for_new_ip()`, exit selection (`set_exit_nodes()`, `pinned_exit()`, `new_circuit()`),
circuit introspection, measurement, `request_with_retry()`, and the `rotate_headers` and
`rate_limit` options.

Only the sync client has the [circuit pool](./pool) and the `stem` control backend.

You have to use it with `async with`: outside the block there is no HTTP session. If the client's
lifecycle doesn't fit in a block, close it with `await client.aclose()`.
