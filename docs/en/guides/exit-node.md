# Choosing the exit node

You can force which country, or which relay, you exit through, which is useful for getting around
destinations that ban certain exit IPs:

```python
with TorClient() as client:
    # Exit through a specific country and confirm the circuit works
    new_ip = client.new_circuit(exit_country="de")
    print(f"Exiting through Germany: {new_ip} ({client.get_exit_country()})")

    # Pin the exit for one block only; on leaving, the previous restriction comes back
    with client.pinned_exit(countries=["nl"]):
        client.request(url)  # exits through the Netherlands

    # Clear any restriction manually
    client.reset_exit_nodes()
```

> ⚠️ **StrictNodes and countries with no exits:** with `strict=True` (the default) Tor uses *only*
> exits that satisfy the restriction. If the country has no usable exits, it cannot build a circuit;
> `new_circuit(verify=True)` (the default) detects this and raises `TorSessionError` with a clear
> message instead of hanging. The restriction persists at the Tor process level until you clear it
> with `reset_exit_nodes()` (or use `pinned_exit`, which on leaving restores whatever was there
> before the block: no restriction, or the `ExitNodes` Tor already had configured).
