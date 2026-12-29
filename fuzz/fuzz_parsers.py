"""Coverage-guided fuzzing of the parsers that read text from outside.

Feeds arbitrary bytes to the control-protocol and bridge-line parsers. They may
reject the input with their documented exception; anything else is a bug.

    uv run --group fuzz python fuzz/fuzz_parsers.py -max_total_time=60
"""

import sys

import atheris

with atheris.instrument_imports():
    from tor_session_manager.bridges import parse_bridge_line
    from tor_session_manager.control import _protocol as proto
    from tor_session_manager.exceptions import BridgeConfigError, ControlSocketError


def _reply_stream(text: str) -> None:
    parser = proto.ReplyParser()
    for raw in text.split("\n"):
        reply = parser.feed(raw)
        if reply is not None:
            assert reply.code.isdigit()
            _ = reply.ok, reply.is_event, reply.message


def _circuit(text: str) -> None:
    circuit = proto.parse_circuit_line(text)
    assert circuit.id and circuit.status


def _stream(text: str) -> None:
    stream = proto.parse_stream_line(text)
    assert stream.id and stream.circ_id


def _router(text: str) -> None:
    assert proto.parse_router_status(text).or_port >= 0


def _values(text: str) -> None:
    proto.parse_kv(text)
    proto.unquote(text)
    if "\r" not in text and "\n" not in text:
        assert proto.unquote(proto.quote(text)) == text


def _bridge(text: str) -> None:
    bridge = parse_bridge_line(text)
    assert parse_bridge_line(bridge.line) == bridge


TARGETS = (_reply_stream, _circuit, _stream, _router, _values, _bridge)


def one_input(data: bytes) -> None:
    provider = atheris.FuzzedDataProvider(data)
    target = TARGETS[provider.ConsumeIntInRange(0, len(TARGETS) - 1)]
    text = provider.ConsumeUnicodeNoSurrogates(provider.remaining_bytes())
    try:
        target(text)
    except (ControlSocketError, BridgeConfigError):
        pass


if __name__ == "__main__":
    atheris.Setup(sys.argv, one_input)
    atheris.Fuzz()
