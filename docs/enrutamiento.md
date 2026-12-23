# Política de enrutamiento

Todos los clientes HTTP de la biblioteca (`TorClient`, `TorClientAsync` y las lanes de
`CircuitPool`) salen de `tor_session_manager.transport` y usan `socks5h://127.0.0.1:<puerto>`
con `trust_env=False`:

- El nombre del destino viaja al proxy y lo resuelve Tor; nunca el resolver local.
- `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, `NO_PROXY` (y sus variantes en minúscula), `.netrc`,
  `SSL_CERT_FILE` y `SSL_CERT_DIR` no cambian la ruta ni lo que se envía, tampoco en redirecciones,
  que sigue el mismo cliente.
- Si el SOCKS no está disponible, la solicitud falla; no se reintenta por una conexión directa.
  Los checkers alternativos de IP conservan la misma ruta.

`request(...)` y `request_with_retry(...)`, en ambos clientes, rechazan con `ValueError` los
argumentos `proxies`, `proxy`, `mounts` y `transport`, incluso con `None`. Elegí el puerto mediante
`socks_port` al crear el cliente. Para una CA personalizada pasá `verify="/ruta/ca.pem"` (o un
`ssl.SSLContext`) al crear el cliente; no desactives la verificación TLS.

Los tests de esta política corren contra un proxy SOCKS5 falso que registra cada túnel, y
comprueban que el destino viaja como nombre (no como IP resuelta localmente), también en
redirecciones y en async.

Esta política cubre los clientes administrados por la biblioteca. `client.proxy_url` y
`client.proxies` no endurecen un cliente externo: si armás el tuyo, pasale `trust_env=False`
y no le agregues overrides por solicitud. El proxy configurado
debe ser un Tor confiable: este enrutamiento no garantiza anonimato ni demuestra por
sí solo que el servidor SOCKS pertenece a Tor.
