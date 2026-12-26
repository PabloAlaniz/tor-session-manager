# Elegir el nodo de salida

Podés forzar por qué país —o por qué relay— salís, útil para esquivar bloqueos del destino que
prohíben ciertas IPs de salida:

```python
with TorClient() as client:
    # Salir por un país específico y confirmar que el circuito funciona
    nueva_ip = client.new_circuit(exit_country="de")
    print(f"Saliendo por Alemania: {nueva_ip} ({client.get_exit_country()})")

    # Pinear el exit solo para un bloque; al salir vuelve la restricción anterior
    with client.pinned_exit(countries=["nl"]):
        client.request(url)  # sale por Países Bajos

    # Limpiar cualquier restricción manualmente
    client.reset_exit_nodes()
```

> ⚠️ **StrictNodes y países sin exits:** con `strict=True` (por defecto) Tor usa *solo* exits que
> cumplan la restricción. Si el país no tiene exits usables, no puede armar circuito;
> `new_circuit(verify=True)` (default) lo detecta y levanta `TorSessionError` con un mensaje claro en
> vez de colgarse. La restricción persiste a nivel del proceso Tor hasta que la limpiás con
> `reset_exit_nodes()` (o usás `pinned_exit`, que al salir repone lo que había antes del bloque:
> ninguna restricción, o el `ExitNodes` que Tor ya tenía configurado).
