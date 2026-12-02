# SPDX-License-Identifier: Apache-2.0
"""Read visible text offline and measure it in the original frame."""
from dataclasses import dataclass
from functools import lru_cache

import cv2
import numpy as np
from rapidocr_onnxruntime import RapidOCR

from agent.perception import View

Box = tuple[int, int, int, int]


@dataclass(frozen=True)
class TextLine:
    text: str
    box: Box
    contrast: float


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


def _measure(rgb: np.ndarray, polygon: np.ndarray, text: str) -> TextLine | None:
    height, width = rgb.shape[:2]
    x, y = np.maximum(polygon.min(axis=0), 0)
    right, bottom = np.minimum(polygon.max(axis=0) + 1, (width, height))
    if x >= right or y >= bottom:
        return None

    crop = rgb[y:bottom, x:right]
    region = np.zeros(crop.shape[:2], dtype=np.uint8)
    cv2.fillConvexPoly(region, polygon - (x, y), 1)
    background = _mode(crop[region != 0])
    distance = np.max(np.abs(crop.astype(np.int16) - background), axis=2) * region
    peak = np.quantile(distance[region != 0], 0.95)
    glyphs = distance >= max(1, peak / 2)
    if not glyphs.any():
        return None

    ink_y, ink_x = np.nonzero(glyphs)
    glyph_box = (x + int(ink_x.min()), y + int(ink_y.min()),
                 x + int(ink_x.max()) + 1, y + int(ink_y.max()) + 1)
    # Use solid ink for contrast. The lighter or darker pixels on glyph edges are blends.
    foreground = _mode(crop[distance >= max(1, peak * 0.9)])
    dark, light = sorted((_luminance(background), _luminance(foreground)))
    return TextLine(text, glyph_box, (light + 0.05) / (dark + 0.05))


def read_lines(view: View) -> tuple[TextLine, ...]:
    """Read lines inside and outside widgets, including faint text."""
    frame = view.frame
    if not frame.tiles:
        return ()
    rgba = np.frombuffer(frame.tiles[0].pixels, dtype=np.uint8).reshape(frame.height, frame.width, 4)
    rgb = rgba[:, :, :3]
    gray = cv2.cvtColor(rgba, cv2.COLOR_RGBA2GRAY)
    # Equalize local contrast for reading only. Measure the untouched colors.
    grid = (max(1, frame.width // 48), max(1, frame.height // 48))
    enhanced = cv2.createCLAHE(clipLimit=5, tileGridSize=grid).apply(gray)
    detected, _ = _reader()(enhanced, use_cls=False)
    return tuple(line for polygon, text, _ in detected or ()
                 if (line := _measure(rgb, np.array(polygon, dtype=np.int32), text)) is not None)
