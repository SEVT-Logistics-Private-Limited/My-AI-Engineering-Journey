"""The label at every plant: its code, and nothing else, as a QR code."""

from __future__ import annotations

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


def read(picture: np.ndarray) -> str | None:
    """The code in this part of a photo, or None. A small code is often only found when the picture is enlarged."""
    if not picture.size:                                # all of it is outside the photo
        return None
    for scale in ENLARGE:
        found = cv2.QRCodeDetector().detectAndDecode(cv2.resize(picture, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC))[0]
        if found:
            return found
    return None
