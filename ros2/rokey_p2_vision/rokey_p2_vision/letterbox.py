"""Letterbox geometry matching ultralytics 8.4.137 `LetterBox`.

Pure numbers. No numpy, cv2, or ultralytics — CI has none of those, and the
mapper contract is this arithmetic plus `map_detections`, not a live model.

The formulas are `LetterBox.get_params` at tag `v8.4.137`
(`ultralytics/data/augment.py`): `center=True`, `scaleup=True`. Predict may
pass `auto=True` or `False`; `imgsz=640` is a multiple of stride 32, so a
square 640 input still gets pad 0 either way. Identity holds for that size.
`round(pad - 0.1)` / `round(pad + 0.1)` is required when the leftover pixels
are odd — otherwise left+right can exceed `imgsz` and the tensor is no longer
square.
"""

from __future__ import annotations

import operator
from typing import NamedTuple

# `imgsz` in models/MANIFEST.md 학습 설정. Do not change independently of that
# file — `tests/ci/test_model_manifest.py` locks the two together.
#
# 960, not 640, because the deployed weights were trained at 960. Which weights
# those are is `models/MANIFEST.md` 「현재 항목」 — a sha spelled out here goes
# stale on every model swap, and the MANIFEST is the SSOT that
# `tests/ci/test_model_manifest.py` already ties this file to.
#
# Inferring at 640 halves the frame instead of scaling it by 0.75, so a
# 150-350px tool reaches the model as 75-175px instead of 112-262px — the size
# range the retrain that first set this value exists to fix.
DEFAULT_IMGSZ = 640
# ultralytics `LetterBox.padding_value`. Grey used in training and predict.
LETTERBOX_PAD_VALUE = 114


class Letterbox(NamedTuple):
    gain: float
    pad_x: int
    pad_y: int
    unpadded_width: int
    unpadded_height: int
    pad_right: int
    pad_bottom: int


def letterbox_params(
    frame_width: int,
    frame_height: int,
    imgsz: int = DEFAULT_IMGSZ,
) -> Letterbox:
    """Return gain and pixel pads to map a frame into a square ``imgsz``.

    ``gain`` is new/old (the scale applied to the shorter side). ``pad_x`` /
    ``pad_y`` are the left / top pads the mapper subtracts.
    """

    try:
        width = operator.index(frame_width)
        height = operator.index(frame_height)
        size = operator.index(imgsz)
    except TypeError as exc:
        raise ValueError("frame dimensions and imgsz must be integers") from exc
    if width <= 0 or height <= 0:
        raise ValueError("frame dimensions must be positive")
    if size <= 0:
        raise ValueError("imgsz must be positive")

    # ultralytics LetterBox.get_params (v8.4.137), new_shape = (imgsz, imgsz).
    ratio = min(size / height, size / width)
    unpadded_width = round(width * ratio)
    unpadded_height = round(height * ratio)
    pad_w = (size - unpadded_width) / 2
    pad_h = (size - unpadded_height) / 2
    # Same split as LetterBox.get_params. round(pad) on both sides fails when
    # the remainder is odd (637x640 → 641 instead of 640).
    pad_x = round(pad_w - 0.1)
    pad_right = round(pad_w + 0.1)
    pad_y = round(pad_h - 0.1)
    pad_bottom = round(pad_h + 0.1)
    return Letterbox(
        gain=ratio,
        pad_x=pad_x,
        pad_y=pad_y,
        unpadded_width=unpadded_width,
        unpadded_height=unpadded_height,
        pad_right=pad_right,
        pad_bottom=pad_bottom,
    )
