"""Map raw YOLO26 export rows to ROS-neutral Detection field values."""

from __future__ import annotations

import math
import operator
from collections.abc import Collection, Mapping, Sequence


def map_detections(
    rows: object,
    *,
    gain: float,
    pad_x: float,
    pad_y: float,
    frame_width: int,
    frame_height: int,
    names: Mapping[int, str] | Sequence[str],
    allowlist: Collection[str],
    min_confidence: float,
    stamp_sec: int,
    stamp_nanosec: int,
) -> list[dict[str, object]]:
    """Convert one frame of ``xyxy, confidence, class_id`` rows.

    Coordinates are expected in the letterboxed model-input coordinate system.
    Returned dictionaries follow ``rokey_p2_interfaces/msg/Detection`` field
    names while omitting the unavailable ``position`` field.
    """

    shape = getattr(rows, "shape", None)
    if shape is not None and (len(shape) != 2 or shape[1] != 6):
        raise ValueError("rows must have shape (N, 6)")

    try:
        raw_rows = list(rows)  # type: ignore[arg-type]
    except TypeError as exc:
        raise ValueError("rows must have shape (N, 6)") from exc
    if any(not hasattr(row, "__len__") or len(row) != 6 for row in raw_rows):
        raise ValueError("rows must have shape (N, 6)")

    gain = float(gain)
    pad_x = float(pad_x)
    pad_y = float(pad_y)
    min_confidence = float(min_confidence)
    if not math.isfinite(gain) or gain <= 0.0:
        raise ValueError("gain must be a positive finite number")
    if not math.isfinite(pad_x) or not math.isfinite(pad_y):
        raise ValueError("padding must be finite")
    if not math.isfinite(min_confidence) or not 0.0 <= min_confidence <= 1.0:
        raise ValueError("min_confidence must be between 0 and 1")

    try:
        width = operator.index(frame_width)
        height = operator.index(frame_height)
        sec = operator.index(stamp_sec)
        nanosec = operator.index(stamp_nanosec)
    except TypeError as exc:
        raise ValueError("frame dimensions and stamp values must be integers") from exc
    if width <= 0 or height <= 0:
        raise ValueError("frame dimensions must be positive")
    if sec < 0 or not 0 <= nanosec <= 999_999_999:
        raise ValueError("stamp values are outside the ROS time range")

    allowed_labels = set(allowlist)
    detections: list[dict[str, object]] = []
    for row in raw_rows:
        try:
            x1, y1, x2, y2, raw_confidence, raw_class_id = (float(value) for value in row)
        except (TypeError, ValueError) as exc:
            raise ValueError("each detection row must contain six numbers") from exc

        if not math.isfinite(raw_confidence):
            raise ValueError("confidence must be finite")
        confidence = min(max(raw_confidence, 0.0), 1.0)
        if confidence == 0.0 or confidence < min_confidence:
            continue

        if not math.isfinite(raw_class_id) or not raw_class_id.is_integer() or raw_class_id < 0.0:
            raise ValueError("class_id must be a non-negative integer")
        class_id = int(raw_class_id)
        try:
            label = names[class_id]
        except (IndexError, KeyError, TypeError) as exc:
            raise ValueError(f"class_id {class_id} is not present in names") from exc
        if not isinstance(label, str) or not label:
            raise ValueError(f"names[{class_id}] must be a non-empty string")
        if label not in allowed_labels:
            continue

        if not all(math.isfinite(value) for value in (x1, y1, x2, y2)):
            raise ValueError("box coordinates must be finite")
        original_x1 = (x1 - pad_x) / gain
        original_y1 = (y1 - pad_y) / gain
        original_x2 = (x2 - pad_x) / gain
        original_y2 = (y2 - pad_y) / gain

        if original_x2 - original_x1 <= 0.0 or original_y2 - original_y1 <= 0.0:
            continue
        if (
            original_x2 <= 0.0
            or original_y2 <= 0.0
            or original_x1 >= width
            or original_y1 >= height
        ):
            continue

        clipped_x1 = min(max(original_x1, 0.0), float(width))
        clipped_y1 = min(max(original_y1, 0.0), float(height))
        clipped_x2 = min(max(original_x2, 0.0), float(width))
        clipped_y2 = min(max(original_y2, 0.0), float(height))
        box_width = clipped_x2 - clipped_x1
        box_height = clipped_y2 - clipped_y1
        if box_width <= 0.0 or box_height <= 0.0:
            continue

        detection_id = f"{sec:d}.{nanosec:09d}:{len(detections):d}"
        if len(detection_id) > 128:
            raise ValueError("detection_id exceeds 128 characters")
        detections.append(
            {
                "detection_id": detection_id,
                "label": label,
                "confidence": confidence,
                "x": min(max(clipped_x1 / width, 0.0), 1.0),
                "y": min(max(clipped_y1 / height, 0.0), 1.0),
                "width": min(max(box_width / width, 0.0), 1.0),
                "height": min(max(box_height / height, 0.0), 1.0),
                "has_position": False,
            }
        )

    return detections
