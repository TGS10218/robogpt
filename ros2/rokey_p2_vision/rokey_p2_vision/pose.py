"""ROS-independent 2D detection bbox to camera-frame 3D deprojection."""

from __future__ import annotations

import math
import operator
from collections.abc import Mapping, Sequence
from statistics import median


def deproject_detection_pose(
    bbox: Mapping[str, object],
    depth: object,
    intrinsics: Mapping[str, object],
    *,
    depth_scale: float,
) -> tuple[float, float, float]:
    """Return the bbox's camera-frame ``(x, y, z)`` point in metres.

    ``bbox`` contains normalized top-left ``x``, ``y``, ``width`` and
    ``height`` values. Pixel bounds use ``floor`` for the top-left edge and
    ``ceil`` for the bottom-right edge, then clamp to the image. The depth
    image must have exactly the ``height`` and ``width`` declared by
    ``intrinsics``; matching dimensions are the only mechanical evidence this
    pure function has that color-space detections are being applied to aligned
    depth rather than native depth.

    Z uses the median of positive depth samples in the clipped ROI. X and Y
    still use the clipped ROI's center pixel: missing or noisy samples should
    change the representative distance, but their locations must not pull the
    detection's viewing ray away from the detector bbox center.

    ``depth_scale`` is required and has no guessed default. Every failure is
    reported as ``ValueError``; this function never returns ``None`` or a
    sentinel point such as ``(0, 0, 0)``.
    """

    x = _finite_field(bbox, "x", "bbox")
    y = _finite_field(bbox, "y", "bbox")
    box_width = _finite_field(bbox, "width", "bbox")
    box_height = _finite_field(bbox, "height", "bbox")
    if box_width <= 0.0 or box_height <= 0.0:
        raise ValueError("bbox width and height must be positive")

    fx = _finite_field(intrinsics, "fx", "intrinsics")
    fy = _finite_field(intrinsics, "fy", "intrinsics")
    cx = _finite_field(intrinsics, "cx", "intrinsics")
    cy = _finite_field(intrinsics, "cy", "intrinsics")
    if fx <= 0.0 or fy <= 0.0:
        raise ValueError("fx and fy must be positive finite numbers")
    frame_width = _positive_int_field(intrinsics, "width")
    frame_height = _positive_int_field(intrinsics, "height")

    try:
        scale = float(depth_scale)
    except (TypeError, ValueError) as exc:
        raise ValueError("depth_scale must be a positive finite number") from exc
    if not math.isfinite(scale) or scale <= 0.0:
        raise ValueError("depth_scale must be a positive finite number")

    depth_height, depth_width = _depth_shape(depth)
    if (depth_height, depth_width) != (frame_height, frame_width):
        raise ValueError("depth dimensions must match CameraInfo height and width")

    right = x + box_width
    bottom = y + box_height
    pixel_edges = (
        x * frame_width,
        y * frame_height,
        right * frame_width,
        bottom * frame_height,
    )
    if not all(math.isfinite(edge) for edge in pixel_edges):
        raise ValueError("bbox pixel bounds must be finite")

    left_px = min(max(math.floor(pixel_edges[0]), 0), frame_width)
    top_px = min(max(math.floor(pixel_edges[1]), 0), frame_height)
    right_px = min(max(math.ceil(pixel_edges[2]), 0), frame_width)
    bottom_px = min(max(math.ceil(pixel_edges[3]), 0), frame_height)
    if left_px >= right_px or top_px >= bottom_px:
        raise ValueError("bbox ROI is empty after clamping")

    z = _roi_median(depth, top_px, bottom_px, left_px, right_px) * scale
    if not math.isfinite(z):
        raise ValueError("scaled depth must be finite")
    u = (left_px + right_px - 1) / 2.0
    v = (top_px + bottom_px - 1) / 2.0
    return ((u - cx) * z / fx, (v - cy) * z / fy, z)


def _roi_median(depth: object, top: int, bottom: int, left: int, right: int) -> float:
    """Median of the positive depth samples inside the clipped ROI.

    Two paths, one contract. The element-wise loop is the reference and works
    on any nested sequence; the array path is the same rule expressed in whole
    -array operations, taken only when the input really is an ndarray.

    The array path exists because the loop is not fast enough to be called from
    a service with a freshness budget: measured on 1280x720, a bbox one half of
    the frame per side takes ~144 ms element-wise against a 150-200 ms budget
    for the entire capture-to-response path (docs/architecture/web-ros.md
    §9-2). The same ROI is ~3 ms through the array path.
    """

    array = _as_ndarray(depth)
    if array is not None:
        return _array_roi_median(array, top, bottom, left, right)
    return _sequence_roi_median(depth, top, bottom, left, right)


def _as_ndarray(depth: object) -> object | None:
    """The depth argument as a real ndarray, or None to use the loop.

    `.shape` alone is not enough: another array-like could carry it without
    supporting the slicing and masking below. numpy is absent from the CI
    dependency set on purpose, so an ImportError simply selects the loop.
    """

    try:
        import numpy
    except ImportError:
        return None
    return depth if isinstance(depth, numpy.ndarray) else None


def _array_roi_median(array: object, top: int, bottom: int, left: int, right: int) -> float:
    import numpy

    roi = array[top:bottom, left:right]  # type: ignore[index]
    if not numpy.issubdtype(roi.dtype, numpy.number):
        raise ValueError("depth must be a rectangular 2D numeric array")
    # Integer dtypes are finite by construction and isfinite rejects some of
    # them outright, so only float arrays are checked for NaN and infinity.
    if numpy.issubdtype(roi.dtype, numpy.floating) and not bool(numpy.isfinite(roi).all()):
        raise ValueError("depth samples must be finite non-negative numbers")
    if bool((roi < 0).any()):
        raise ValueError("depth samples must be finite non-negative numbers")
    valid = roi[roi > 0]
    if valid.size == 0:
        raise ValueError("bbox ROI contains no valid depth samples")
    return float(numpy.median(valid))


def _sequence_roi_median(depth: object, top: int, bottom: int, left: int, right: int) -> float:
    valid_depths: list[float] = []
    for row_index in range(top, bottom):
        for column_index in range(left, right):
            try:
                raw_depth = float(depth[row_index][column_index])  # type: ignore[index]
            except (IndexError, KeyError, TypeError, ValueError) as exc:
                raise ValueError("depth must be a rectangular 2D numeric array") from exc
            if not math.isfinite(raw_depth) or raw_depth < 0.0:
                raise ValueError("depth samples must be finite non-negative numbers")
            if raw_depth > 0.0:
                valid_depths.append(raw_depth)

    if not valid_depths:
        raise ValueError("bbox ROI contains no valid depth samples")
    return float(median(valid_depths))


def _finite_field(values: Mapping[str, object], name: str, owner: str) -> float:
    try:
        value = float(values[name])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"{owner}.{name} must be a finite number") from exc
    if not math.isfinite(value):
        raise ValueError(f"{owner}.{name} must be a finite number")
    return value


def _positive_int_field(values: Mapping[str, object], name: str) -> int:
    try:
        value = operator.index(values[name])
    except (KeyError, TypeError) as exc:
        raise ValueError(f"intrinsics.{name} must be a positive integer") from exc
    if value <= 0:
        raise ValueError(f"intrinsics.{name} must be a positive integer")
    return value


def _depth_shape(depth: object) -> tuple[int, int]:
    shape = getattr(depth, "shape", None)
    if shape is not None:
        try:
            if len(shape) != 2:
                raise ValueError("depth must be two-dimensional")
            return operator.index(shape[0]), operator.index(shape[1])
        except (TypeError, IndexError) as exc:
            raise ValueError("depth must be a rectangular 2D array") from exc

    if isinstance(depth, (str, bytes)) or not isinstance(depth, Sequence):
        raise ValueError("depth must be a rectangular 2D array")
    depth_height = len(depth)
    if depth_height == 0:
        return 0, 0
    try:
        depth_width = len(depth[0])  # type: ignore[arg-type]
        if any(len(row) != depth_width for row in depth):  # type: ignore[arg-type]
            raise ValueError("depth must be a rectangular 2D array")
    except TypeError as exc:
        raise ValueError("depth must be a rectangular 2D array") from exc
    return depth_height, depth_width
