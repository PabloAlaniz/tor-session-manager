# pytest fixture

The package registers a `tor_client` fixture (via a pytest entry point) that provides a ready
`TorClient`, or **skips** the test if Tor isn't running:

```python
def test_mi_scraper(tor_client):
    assert tor_client.get_ip()  # skipped automatically if Tor isn't available
```
