"""Finding a block in a picture: colour, position from depth, rotation from the outline of its top face.

``detect`` looks at one picture; the skill that moves the robot to look is in ``find.py``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import cv2
import numpy as np

from .camera import Picture
from .house import BLOCK_M
from .world import fold_quarter

BLOCKS = ("RED_BLOCK", "BLUE_BLOCK", "GREEN_BLOCK")
# hue ranges in degrees; red wraps around 0
HUES = {"RED_BLOCK": (345.0, 15.0), "GREEN_BLOCK": (95.0, 160.0), "BLUE_BLOCK": (205.0, 250.0)}
MIN_SATURATION, MIN_VALUE = 0.55, 0.12
TOP_BAND_M = 0.006                      # a point this close to the expected height belongs to the top face
SIDE_TOL_M = 0.007                      # a whole top face has sides this close to 4 cm
MIN_PIXELS = 60
MIN_PIXELS_ABOVE = 20                   # from the ceiling: a block on the floor is the smallest, 44 pixels or more


def _hue_mask(h: np.ndarray, block: str) -> np.ndarray:
    lo, hi = HUES[block]
    return (h >= lo) | (h <= hi) if lo > hi else (h >= lo) & (h <= hi)


def masks(rgb: np.ndarray) -> dict[str, np.ndarray]:
    """Which pixels have which block colour. ``rgb`` is uint8 or 0..1."""
    img = np.asarray(rgb)
    img = img.astype(np.float32) / 255 if img.dtype == np.uint8 else img.astype(np.float32)
    hsv = cv2.cvtColor(img, cv2.COLOR_RGB2HSV)
    vivid = (hsv[..., 1] >= MIN_SATURATION) & (hsv[..., 2] >= MIN_VALUE)
    return {b: vivid & _hue_mask(hsv[..., 0], b) for b in BLOCKS}


def classify_rgb(rgb: tuple[float, ...]) -> str | None:
    """The block this colour would be taken for, or None."""
    return next((b for b, m in masks(np.array([[rgb]], np.float32)).items() if m[0, 0]), None)


@dataclass(frozen=True)
class Seen:
    """One block in one picture, in map coordinates."""

    block: str
    x: float
    y: float
    top: float                          # height of the top face above the floor
    yaw: float                          # folded to -45..45 degrees: a cube looks the same every quarter turn
    whole: bool                         # the whole top face is in the picture and has the right size
    pixels: int


def detect(picture: Picture, surface_height: float, least: int = MIN_PIXELS) -> list[Seen]:
    """Every block that lies on a surface of this height, biggest first. ``least``: fewer pixels are not a block."""
    out = []
    h, w = picture.depth.shape
    want = surface_height + BLOCK_M
    for block, mask in masks(picture.rgb).items():
        rows, cols = np.nonzero(mask)
        if len(rows) < least:
            continue
        p = picture.points(rows, cols)
        here = (p[:, 2] > surface_height - 0.01) & (p[:, 2] < want + 0.03)
        if here.sum() < least:
            continue
        rows, cols, p = rows[here], cols[here], p[here]
        face = np.abs(p[:, 2] - want) < TOP_BAND_M
        cut = bool(rows.min() <= 1 or rows.max() >= h - 2 or cols.min() <= 1 or cols.max() >= w - 2)
        if face.sum() < least:                                  # lying oddly, or only a side is visible
            c = np.median(p, axis=0)
            out.append(Seen(block, float(c[0]), float(c[1]), float(p[:, 2].max()), 0.0, False, int(here.sum())))
            continue
        (cx, cy), (a, b), angle = cv2.minAreaRect(p[face, :2].astype(np.float32) * 1000)
        whole = not cut and all(abs(s / 1000 - BLOCK_M) < SIDE_TOL_M for s in (a, b))
        out.append(Seen(block, cx / 1000, cy / 1000, float(np.median(p[face, 2])), fold_quarter(math.radians(angle)),
                        whole, int(face.sum())))
    return sorted(out, key=lambda s: -s.pixels)


def held_block(picture: Picture) -> str | None:
    """The block between the fingers: its colour fills the middle of the bottom edge, closer than any lifted-off table.

    A tilted grip shows only the last rows of the picture; a block left behind would be at least 23 cm away."""
    h, w = picture.depth.shape
    part = (slice(h - 6, h), slice(w // 2 - 25, w // 2 + 25))
    near = picture.depth[part] < 0.19
    for block, mask in masks(picture.rgb[part]).items():
        if (mask & near).mean() > 0.5:
            return block
    return None


def agree(looks: list[Seen], distance: float = 0.005, angle: float = math.radians(4)) -> Seen | None:
    """The middle of several looks at one block, or None when they do not agree."""
    if len({s.block for s in looks}) != 1 or not all(s.whole for s in looks):
        return None
    x, y, top = (float(np.median([getattr(s, k) for s in looks])) for k in ("x", "y", "top"))
    ref = looks[0].yaw
    turns = [fold_quarter(s.yaw - ref) for s in looks]
    yaw = fold_quarter(ref + float(np.median(turns)))
    if any(math.hypot(s.x - x, s.y - y) > distance or abs(fold_quarter(s.yaw - yaw)) > angle for s in looks):
        return None
    return Seen(looks[0].block, x, y, top, yaw, True, min(s.pixels for s in looks))
