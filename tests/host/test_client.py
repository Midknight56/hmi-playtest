# SPDX-License-Identifier: Apache-2.0
import struct
from pathlib import Path

import pytest

from agent.probe_client import Frame, ProtocolError, unpack_header

FIXTURE = Path(__file__).resolve().parents[2] / "build/host/fixture.bin"


def test_c_fixture():
    data = FIXTURE.read_bytes()
    assert unpack_header(data[:16]) == (3, 40, 0x01020304)
    frame = Frame.decode(data[16:])
    assert (frame.frame_id, frame.width, frame.height) == (7, 1, 1)
    tile, = frame.tiles
    assert (tile.x, tile.y, tile.width, tile.height, tile.pixels) == (
        0, 0, 1, 1, bytes.fromhex("112233ff"))


@pytest.mark.parametrize("modify", [
    lambda b: b[:-1], lambda b: b + b"x",
    lambda b: b[:20] + struct.pack("!I", 2) + b[24:],
    lambda b: b[:12] + struct.pack("!I", 99) + b[16:],
])
def test_malformed_frame(modify):
    with pytest.raises(ProtocolError):
        Frame.decode(modify(FIXTURE.read_bytes()[16:]))
