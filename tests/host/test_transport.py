# SPDX-License-Identifier: Apache-2.0
"""Check every request on a local stream, including short reads and errors."""
import socket
import struct

import pytest

from agent.probe_client import Action, InputKind, ProbeClient, ProbeError, ProtocolError


def message(kind, data=b"", seq=1):
    return struct.pack("!4sBBHII", b"HMIT", 0, 1, kind, len(data), seq) + data


@pytest.fixture
def stream():
    local, peer = socket.socketpair()
    client = ProbeClient("localhost")
    client.sock = local
    try:
        yield client, peer
    finally:
        local.close()
        peer.close()


def test_actions(stream):
    client, peer = stream
    for seq, kind in enumerate(InputKind, start=1):
        peer.sendall(message(5, seq=seq))
        client.inject(Action(kind, 12, 34, 5, 6, 7))
        assert peer.recv(128) == message(4, struct.pack("!6I", seq, 12, 34, 5, 6, 7), seq)


def test_wait_and_facts(stream):
    client, peer = stream
    peer.sendall(message(7, struct.pack("!2I", 17, 0)))
    assert client.wait_for_change(17, 500) == (17, False)
    assert peer.recv(128) == message(6, struct.pack("!2I", 17, 500))
    data = b'{"cursor":8,"processes":[],"threads":[],"crashes":[],"logs":[]}'
    peer.sendall(message(9, data, 2))
    assert client.facts(12, 3)["cursor"] == 8
    assert peer.recv(128) == message(8, struct.pack("!2I", 12, 3), 2)


def test_error_reply(stream):
    client, peer = stream
    peer.sendall(message(10, struct.pack("!I", 2) + b"Unavailable"))
    with pytest.raises(ProbeError, match="Unavailable") as error:
        client.get_frame(7)
    assert error.value.code == 2
    assert peer.recv(128) == message(2, struct.pack("!I", 7))


@pytest.mark.parametrize("reply", [message(1, seq=2), message(1)[:8], message(5)])
def test_invalid_replies(stream, reply):
    client, peer = stream
    peer.sendall(reply)
    peer.shutdown(socket.SHUT_WR)
    with pytest.raises(ProtocolError):
        client.hello()
