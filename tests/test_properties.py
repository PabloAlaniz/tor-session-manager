"""Property tests: the parsers of text that comes from outside never misbehave."""

import string

from hypothesis import given
from hypothesis import strategies as st

from tor_session_manager.bridges import Bridge, parse_bridge_line
from tor_session_manager.control import _protocol as proto
from tor_session_manager.exceptions import BridgeConfigError, ControlSocketError
from tor_session_manager.exits import format_exit_nodes

# A line as it reaches the parsers: any text without the CR/LF that ends it.
line = st.text(st.characters(blacklist_characters="\r\n"), max_size=200)
HEX = "0123456789ABCDEFabcdef"


@given(line)
def test_quote_round_trips(value):
    assert proto.unquote(proto.quote(value)) == value


@given(st.text(string.ascii_letters + string.digits + ' =\\"-_{}$,.:/', max_size=80))
def test_a_quoted_value_survives_key_value_parsing(value):
    parsed = proto.parse_kv(f"KEY={proto.quote(value)} OTHER=1")
    assert parsed == {"KEY": value, "OTHER": "1"}


@given(st.lists(line, max_size=30))
def test_reply_parser_only_fails_with_a_socket_error(lines):
    parser = proto.ReplyParser()
    for raw in lines:
        try:
            reply = parser.feed(raw)
        except ControlSocketError:
            return
        assert reply is None or reply.code.isdigit()


@given(line)
def test_circuit_lines_parse_or_fail_cleanly(raw):
    try:
        circuit = proto.parse_circuit_line(raw)
    except ControlSocketError:
        return
    assert circuit.id and circuit.status
    assert all(isinstance(hop, tuple) and len(hop) == 2 for hop in circuit.path)


@given(st.text(max_size=400))
def test_router_status_parses_or_fails_cleanly(text):
    try:
        relay = proto.parse_router_status(text)
    except ControlSocketError:
        return
    assert isinstance(relay.or_port, int)


@given(st.text(max_size=200))
def test_bridge_lines_parse_or_fail_cleanly(text):
    try:
        bridge = parse_bridge_line(text)
    except BridgeConfigError:
        return
    assert isinstance(bridge, Bridge) and bridge.address
    # What was parsed writes back to a line that parses to the same bridge.
    assert parse_bridge_line(bridge.line) == bridge


@given(
    st.lists(st.text(max_size=6), max_size=3),
    st.lists(st.text(HEX + "$ ,{}", max_size=44), max_size=3),
)
def test_exit_nodes_only_ever_contain_validated_tokens(countries, fingerprints):
    try:
        value = format_exit_nodes(countries=countries, fingerprints=fingerprints)
    except ValueError:
        return
    for token in value.split(","):
        country = len(token) == 4 and token[0] == "{" and token[-1] == "}"
        relay = len(token) == 41 and token[0] == "$" and set(token[1:]) <= set(HEX)
        assert country or relay


token = st.text(st.characters(blacklist_categories=("Z", "C")), min_size=1, max_size=12)


@given(st.lists(token, min_size=7, max_size=10))
def test_router_status_shaped_lines_parse_or_fail_cleanly(tokens):
    try:
        relay = proto.parse_router_status("r " + " ".join(tokens))
    except ControlSocketError:
        return
    assert isinstance(relay.or_port, int) and relay.nickname == tokens[0]


@given(token, token, st.lists(token, max_size=4))
def test_circuit_shaped_lines_parse_or_fail_cleanly(circuit_id, status, rest):
    circuit = proto.parse_circuit_line(" ".join([circuit_id, status, *rest]))
    assert (circuit.id, circuit.status) == (circuit_id, status)
