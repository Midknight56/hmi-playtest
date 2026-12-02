# SPDX-License-Identifier: Apache-2.0
"""Perception returns widget candidates for a fully assembled display frame."""
from dataclasses import dataclass
from hashlib import blake2b
from struct import pack

from agent.probe_client import Frame, Tile


@dataclass(frozen=True)
class Widget:
    """A display rectangle with an empty label when no text is read."""
    label: str
    x: int
    y: int
    width: int
    height: int


@dataclass(frozen=True)
class View:
    """A stable screen key, a full frame and the widgets found in that frame."""
    key: str
    frame: Frame
    widgets: tuple[Widget, ...]


def assemble_frame(frame: Frame, previous: Frame | None = None) -> Frame:
    """Apply changed tiles to a previous assembled frame."""
    width, height = frame.width, frame.height
    if len(frame.tiles) == 1:
        tile = frame.tiles[0]
        if (tile.x, tile.y, tile.width, tile.height) == (0, 0, width, height):
            return frame
    if previous is not None and (previous.width, previous.height) == (width, height):
        if not frame.tiles:
            return Frame(frame.frame_id, width, height, previous.tiles)
        pixels = bytearray(previous.tiles[0].pixels)
    else:
        pixels = bytearray(width * height * 4)
    for tile in frame.tiles:
        row_bytes = tile.width * 4
        for row in range(tile.height):
            start = ((tile.y + row) * width + tile.x) * 4
            first = row * row_bytes
            pixels[start:start + row_bytes] = tile.pixels[first:first + row_bytes]
    return Frame(frame.frame_id, width, height, (Tile(0, 0, width, height, bytes(pixels)),))


def _rectangles(rgb: bytes, width: int, height: int) -> tuple[Widget, ...]:
    # Group adjacent samples of each flat fill. A button can contain text holes.
    stride = 4
    columns = (width + stride - 1) // stride
    rows = (height + stride - 1) // stride
    samples = [rgb[offset:offset + 3]
               for y in range(0, height, stride)
               for offset in range(y * width * 3, (y + 1) * width * 3, stride * 3)]
    widgets = []
    for start, color in enumerate(samples):
        if color is None:
            continue
        samples[start] = None
        pending = [start]
        top, left = divmod(start, columns)
        bottom, right = top, left
        count = 0
        while pending:
            index = pending.pop()
            y, x = divmod(index, columns)
            left, right = min(left, x), max(right, x)
            top, bottom = min(top, y), max(bottom, y)
            count += 1
            for neighbor in (index - 1 if x else index,
                             index + 1 if x + 1 < columns else index,
                             index - columns if y else index,
                             index + columns if y + 1 < rows else index):
                if samples[neighbor] == color:
                    samples[neighbor] = None
                    pending.append(neighbor)
        w = min(width, (right + 1) * stride) - left * stride
        h = min(height, (bottom + 1) * stride) - top * stride
        filled = count / ((right - left + 1) * (bottom - top + 1))
        if (32 <= w <= width // 2 and 24 <= h <= max(96, height // 5)
                and 1.15 <= w / h <= 12 and filled >= 0.6):
            widgets.append(Widget("", left * stride, top * stride, w, h))
    return tuple(sorted(widgets, key=lambda widget: (widget.y, widget.x)))


def perceive(frame: Frame) -> View:
    """Find flat button candidates and key the view by its visible pixels."""
    frame = assemble_frame(frame)
    rgba = frame.tiles[0].pixels
    rgb = bytearray(frame.width * frame.height * 3)
    for channel in range(3):
        rgb[channel::3] = rgba[channel::4]
    digest = blake2b(digest_size=16)
    digest.update(pack("!II", frame.width, frame.height))
    digest.update(rgb)
    return View(digest.hexdigest(), frame, _rectangles(bytes(rgb), frame.width, frame.height))
