# Cliente async

Para scraping paralelo hay un cliente async, `TorClientAsync`, incluido en la instalación base:

```python
import asyncio
from tor_session_manager import TorClientAsync


async def main():
    async with TorClientAsync(max_concurrency=10) as client:
        print(await client.get_ip())

        # Descargar muchas URLs concurrentemente (acotado por max_concurrency)
        urls = ["https://httpbin.org/get"] * 50
        responses = await client.gather_requests(urls)
        ok = [r for r in responses if r is not None]
        print(f"{len(ok)}/{len(urls)} OK")

        # También async: rotate(), request_with_retry(), benchmark(),
        # set_exit_country(), new_circuit()
        await client.rotate()


asyncio.run(main())
```

Los requests van por un `httpx.AsyncClient` ruteado por Tor y devuelven `httpx.Response`, igual que
el cliente sync. El control (rotate, selección de exit) usa el cliente de control asyncio propio,
sin hilos. Cada URL que falla en `gather_requests` queda como `None` en su posición, sin cortar el
lote.

`TorClientAsync` cubre el núcleo del cliente sync, no toda su API: la introspección de circuitos,
el pool, `rotate_headers`, `rate_limit` y `wait_for_new_ip()` existen solo en `TorClient`. Además
hay que usarlo siempre con `async with`.
