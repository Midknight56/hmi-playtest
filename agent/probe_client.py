# SPDX-License-Identifier: Apache-2.0
"""Synchronous client for the format defined by probe/core/proto.h."""
import json
import socket
import struct
from dataclasses import dataclass
from enum import IntEnum
from typing import TypedDict

HEADER = struct.Struct("!4sBBHII")
MAX_BODY = 64 * 1024 * 1024


class Message(IntEnum):
    HELLO, GET_FRAME, FRAME, INJECT, ACK, WAIT, CHANGE, FACTS, FACTS_REPLY, ERROR = range(1, 11)


class InputKind(IntEnum):
    DOWN, MOVE, UP, POINTER, KEY = range(1, 6)


class ProtocolError(ValueError):
    """Invalid or incomplete message."""


class ProbeError(RuntimeError):
    """A valid error reply from the probe."""

    def __init__(self, code: int, detail: str):
        super().__init__(detail)
        self.code = code


class Process(TypedDict):
    pid: int
    name: str
    memory_bytes: int | None


class Thread(TypedDict):
    pid: int
    tid: int
    state: str
    blocked_on_pid: int | None


class Crash(TypedDict):
    pid: int
    notice: str


class LogLine(TypedDict):
    pid: int
    line: str


class Facts(TypedDict):
    cursor: int
    processes: list[Process]
    threads: list[Thread]
    crashes: list[Crash]
    logs: list[LogLine]


def unpack_header(data: bytes) -> tuple[int, int, int]:
    if len(data) != HEADER.size:
        raise ProtocolError("Incomplete header")
    magic, major, minor, kind, size, sequence = HEADER.unpack(data)
    if (magic, major, minor) != (b"HMIT", 0, 1) or size > MAX_BODY:
        raise ProtocolError("Unknown version, magic or size")
    return kind, size, sequence


@dataclass(frozen=True)
class Action:
    kind: InputKind
    x: int = 0
    y: int = 0
    contact: int = 0
    value: int = 0
    flags: int = 0


@dataclass(frozen=True)
class Tile:
    x: int
    y: int
    width: int
    height: int
    pixels: bytes


@dataclass(frozen=True)
class Frame:
    frame_id: int
    width: int
    height: int
    tiles: tuple[Tile, ...]

    @classmethod
    def decode(cls, data: bytes):
        if len(data) < 20:
            raise ProtocolError("Incomplete frame")
        fid, width, height, fmt, count = struct.unpack_from("!5I", data)
        if not fid or not width or not height or fmt != 1:
            raise ProtocolError("Invalid frame metadata")
        tiles = []
        offset = 20
        for _ in range(count):
            if offset + 16 > len(data):
                raise ProtocolError("Incomplete tile header")
            x, y, w, h = struct.unpack_from("!4I", data, offset)
            offset += 16
            end = offset + w * h * 4
            if not w or not h or x + w > width or y + h > height or end > len(data):
                raise ProtocolError("Invalid tile extent")
            tiles.append(Tile(x, y, w, h, data[offset:end]))
            offset = end
        if offset != len(data):
            raise ProtocolError("Unexpected trailing pixels")
        return cls(fid, width, height, tuple(tiles))


class ProbeClient:
    """One connection for one caller. Enter the context to connect."""

    def __init__(self, host: str, port: int = 8000, timeout: float = 10.0):
        self.address = host, port
        self.timeout = timeout
        self.sequence = 0
        self.sock: socket.socket | None = None

    def __enter__(self):
        self.sock = socket.create_connection(self.address, self.timeout)
        return self

    def __exit__(self, *exc):
        if self.sock is not None:
            self.sock.close()
            self.sock = None

    def _read(self, size):
        data = bytearray()
        while len(data) < size:
            part = self.sock.recv(min(size - len(data), 65536))
            if not part:
                raise ProtocolError("Connection closed inside reply")
            data.extend(part)
        return bytes(data)

    def _request(self, kind, reply, body=b""):
        if self.sock is None:
            raise RuntimeError("Open ProbeClient in a with statement")
        self.sequence = (self.sequence + 1) & 0xffffffff
        header = HEADER.pack(b"HMIT", 0, 1, kind, len(body), self.sequence)
        self.sock.sendall(header + body)
        received, size, seq = unpack_header(self._read(HEADER.size))
        if seq != self.sequence:
            raise ProtocolError("Wrong reply sequence")
        data = self._read(size)
        if received == Message.ERROR and size >= 4:
            raise ProbeError(struct.unpack_from("!I", data)[0], data[4:].decode())
        if received != reply:
            raise ProtocolError("Wrong reply type")
        return data

    def hello(self) -> None:
        if self._request(Message.HELLO, Message.HELLO):
            raise ProtocolError("Unexpected hello payload")

    def get_frame(self, since_id: int = 0) -> Frame:
        return Frame.decode(self._request(Message.GET_FRAME, Message.FRAME,
                                          struct.pack("!I", since_id)))

    def inject(self, action: Action) -> None:
        body = struct.pack("!6I", action.kind, action.x, action.y,
                           action.contact, action.value, action.flags)
        if self._request(Message.INJECT, Message.ACK, body):
            raise ProtocolError("Unexpected input receipt")

    def wait_for_change(self, since_id: int, timeout_ms: int) -> tuple[int, bool]:
        body = struct.pack("!2I", since_id, timeout_ms)
        if self.sock is None:
            raise RuntimeError("Open ProbeClient in a with statement")
        self.sock.settimeout(self.timeout + timeout_ms / 1000)
        try:
            data = self._request(Message.WAIT, Message.CHANGE, body)
        finally:
            self.sock.settimeout(self.timeout)
        if len(data) != 8:
            raise ProtocolError("Invalid change reply")
        fid, changed = struct.unpack("!2I", data)
        if changed > 1:
            raise ProtocolError("Invalid change flag")
        return fid, bool(changed)

    def facts(self, pid: int = 0, after_cursor: int = 0) -> Facts:
        data = self._request(Message.FACTS, Message.FACTS_REPLY,
                             struct.pack("!2I", pid, after_cursor))
        return json.loads(data)
