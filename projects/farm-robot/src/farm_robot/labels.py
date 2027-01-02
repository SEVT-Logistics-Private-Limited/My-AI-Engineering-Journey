"""The label at every plant: its code, and nothing else, as a QR code."""

from __future__ import annotations

from collections.abc import Sequence

import cv2
import numpy as np

MODULES = 21                            # the smallest QR code. It holds 20 characters: enough for POP1234567-R200-P100
ENLARGE = (1, 2, 3, 4)


def draw(code: str, rim: int) -> np.ndarray:
    """The label as a picture with one pixel for each module: the code with a white rim."""
    p = cv2.QRCodeEncoder_Params()
    p.version, p.correction_level = 1, cv2.QRCODE_ENCODER_CORRECT_LEVEL_M
    try:
        image = cv2.QRCodeEncoder_create(p).encode(code)
    except cv2.error as e:
        raise ValueError(f"the code {code!r} is too long for a label") from e
    border = (image.shape[0] - MODULES) // 2            # OpenCV adds its own
    return cv2.copyMakeBorder(image[border:border + MODULES, border:border + MODULES], rim, rim, rim, rim,
                              cv2.BORDER_CONSTANT, value=255)


def read(picture: np.ndarray, limits: Sequence[float] = ()) -> str | None:
    """The code in this part of a photo, or None. A small code is often only found when the picture is enlarged. Half in the shade it is
    only found with the right limit between black and white: ``limits`` are tried one after another, as shares of the brightest part."""
    if not picture.size:                                # all of it is outside the photo
        return None
    grey = picture if picture.ndim == 2 else cv2.cvtColor(picture, cv2.COLOR_RGB2GRAY)
    white = float(np.percentile(grey, 99))
    ways = [grey] + [cv2.threshold(grey, part * white, 255, cv2.THRESH_BINARY)[1] for part in limits]
    for scale in ENLARGE:
        for way in ways:
            found = cv2.QRCodeDetector().detectAndDecode(cv2.resize(way, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC))[0]
            if found:
                return found
    return None
