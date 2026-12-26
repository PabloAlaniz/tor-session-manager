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

        # El resto de la API es la del cliente sync, con await
        await client.rotate()
        print(await client.get_exit_country())


asyncio.run(main())
```

Los requests van por un `httpx.AsyncClient` ruteado por Tor y devuelven `httpx.Response`, igual que
el cliente sync. El control (rotate, selección de exit) usa el cliente de control asyncio propio,
sin hilos.

## URLs que fallan

Cada URL que falla en `gather_requests` queda como `None` en su posición, sin cortar el lote. Para
saber por qué falló, pasá `return_exceptions=True`: en esa posición queda la excepción.

```python
results = await client.gather_requests(urls, return_exceptions=True)
for url, result in zip(urls, results):
    if isinstance(result, Exception):
        print(f"{url}: {result!r}")
```

## Diferencias con el cliente sync

`TorClientAsync` tiene los mismos métodos que `TorClient`, con `await`: rotación,
`wait_for_new_ip()`, selección de exit (`set_exit_nodes()`, `pinned_exit()`, `new_circuit()`),
introspección de circuitos, medición, `request_with_retry()`, y las opciones `rotate_headers` y
`rate_limit`.

Solo el cliente sync tiene el [pool de circuitos](./pool) y el backend de control `stem`.

Hay que usarlo con `async with`: fuera del bloque no hay sesión HTTP. Si el ciclo de vida del
cliente no entra en un bloque, cerralo con `await client.aclose()`.
