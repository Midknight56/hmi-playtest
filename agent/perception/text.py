# SPDX-License-Identifier: Apache-2.0
"""Read text without a network connection and measure its original contrast."""
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from rapidocr_onnxruntime import RapidOCR

from agent.perception import View

Box = tuple[int, int, int, int]


@dataclass(frozen=True)
class TextLine:
    text: str
    box: Box
    contrast: float

    def touches_right(self, widget: Box) -> bool:
        left, top, right, bottom = self.box
        widget_left, widget_top, edge, widget_bottom = widget
        return widget_left <= left < edge <= right and widget_top <= top < bottom <= widget_bottom


def rgb_pixels(view: View) -> np.ndarray:
    frame = view.frame
    return np.frombuffer(frame.tiles[0].pixels, dtype=np.uint8).reshape(frame.height, frame.width, 4)[:, :, :3]


@lru_cache(maxsize=1)
def _reader() -> RapidOCR:
    return RapidOCR(intra_op_num_threads=1, inter_op_num_threads=1)


def _mode(colors: np.ndarray) -> np.ndarray:
    choices, counts = np.unique(colors.reshape(-1, 3), axis=0, return_counts=True)
    return choices[counts.argmax()]


def _luminance(rgb: np.ndarray) -> float:
    rgb = rgb / 255
    linear = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    return float(linear @ [0.2126, 0.7152, 0.0722])


def read_line(view: View, region: Box) -> TextLine | None:
    """Read a single line on a flat background in the given pixel rectangle."""
    x, y, right, bottom = region
    if not (0 <= x < right <= view.frame.width and 0 <= y < bottom <= view.frame.height):
        return None
    crop = rgb_pixels(view)[y:bottom, x:right]
    background = _mode(crop)
    mask = np.max(np.abs(crop.astype(np.int16) - background), axis=2) > 3
    if not mask.any():
        return None

    # Recognition sees boosted edges. Contrast still uses the captured colours.
    boosted = np.repeat((mask.astype(np.uint8) * 255)[:, :, None], 3, axis=2)
    lines, _ = _reader()(boosted, use_cls=False)
    if not lines:
        return None
    words = sorted(lines, key=lambda line: min(point[0] for point in line[0]))
    coordinates = np.array([point for polygon, _, _ in words for point in polygon], dtype=int)
    low, high = coordinates.min(axis=0), coordinates.max(axis=0)
    foreground = _mode(crop[mask])
    dark, light = sorted((_luminance(background), _luminance(foreground)))
    return TextLine(" ".join(word for _, word, _ in words),
                    (x + int(low[0]), y + int(low[1]), x + int(high[0]), y + int(high[1])),
                    (light + 0.05) / (dark + 0.05))
