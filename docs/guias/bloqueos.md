# Detección de bloqueos y auto-rotación

Muchos sitios bloquean IPs de salida Tor (Cloudflare, CAPTCHA, 403/429). `request_with_retry()`
detecta esas respuestas y rota a un exit nuevo automáticamente hasta pasar:

```python
with TorClient() as client:
    # Rota de exit hasta obtener una respuesta no bloqueada (o levanta BlockedResponseError)
    response = client.request_with_retry(
        "https://sitio-que-bloquea-tor.com", max_rotations=5
    )
    print(response.status_code)

    # ¿El exit actual está bloqueado por este sitio?
    motivo = client.is_exit_blocklisted("https://sitio-que-bloquea-tor.com")
    if motivo:
        print(f"Exit bloqueado: {motivo}")
```

La detección (`detect_block`) reconoce challenges de Cloudflare/CAPTCHA en el body y statuses de
bloqueo (403/429/503). Es **heurística** —un 403 legítimo puede parecer un bloqueo—, así que los
marcadores y statuses son ajustables:

```python
response = client.request_with_retry(
    url,
    markers=("acceso denegado", "captcha"),  # marcadores de challenge propios
    statuses={403, 429, 503, 418},  # statuses considerados bloqueo
)
```

Cuando se agotan las rotaciones sin éxito, levanta `BlockedResponseError` (con `.reason` y
`.response` para inspeccionar el último intento).
