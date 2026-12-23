# Fixture de pytest

El paquete registra una fixture `tor_client` (vía entry point de pytest) que provee un `TorClient`
listo, o **skipea** el test si Tor no está corriendo:

```python
def test_mi_scraper(tor_client):
    assert tor_client.get_ip()  # se saltea automáticamente si no hay Tor
```
