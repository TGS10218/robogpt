"""Class-agnostic blobs from one or more camera-frame clouds.

Scan views are already unprojected. A caller that has four robot poses may
pass a 3x4 ``cam_to_map`` per view; this module applies that matrix and does
not load Hand-Eye YAML, import TF, or name a robot frame. Voxel leaf and the
support floor are the grasp package's existing millimetres.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from rokey_p2_vision.grasp.geometry import (
    GRIPPER_MAX_APERTURE_M,
    MIN_SEGMENT_POINTS,
    VOXEL_LEAF_M,
    _dot,
    _pca,
    _sub,
    _voxel_downsample,
    cluster_euclidean,
)
from rokey_p2_vision.grasp.table_remove import (
    SEAT_FLOOR_M,
    SupportPlane,
    _unproject_frame,
    fit_dominant_support,
    points_above_support,
    project_point_onto_support,
)

Vec3 = tuple[float, float, float]
Mat3x4 = tuple[tuple[float, float, float, float], ...]

CLUSTER_EPS_M = 0.015
"""DBSCAN neighbour radius. Fifteen millimetres, as the mapping ticket named."""

GEOMETRY_LABEL_PREFIX = "geometry:object_"


@dataclass(frozen=True, slots=True)
class ScanView:
    """One capture's camera-optical cloud, optionally mapped by a 3x4."""

    points: tuple[Vec3, ...]
    cam_to_map: Mat3x4 | None = None


@dataclass(frozen=True, slots=True)
class ObjectBlob:
    """One raised cluster after the support plane is stripped."""

    index: int
    centroid: Vec3
    support_surface_point: Vec3 | None
    grasp_width_m: float
    box_xywh: tuple[float, float, float, float]


def _apply_cam_to_map(point: Vec3, matrix: Mat3x4 | None) -> Vec3:
    if matrix is None:
        return point
    if len(matrix) < 3 or any(len(row) < 4 for row in matrix[:3]):
        raise ValueError("cam_to_map must be a 3x4 matrix")
    return (
        matrix[0][0] * point[0] + matrix[0][1] * point[1] + matrix[0][2] * point[2] + matrix[0][3],
        matrix[1][0] * point[0] + matrix[1][1] * point[1] + matrix[1][2] * point[2] + matrix[1][3],
        matrix[2][0] * point[0] + matrix[2][1] * point[1] + matrix[2][2] * point[2] + matrix[2][3],
    )


def integrate_views(
    views: Sequence[ScanView],
    *,
    voxel_m: float = VOXEL_LEAF_M,
) -> list[Vec3]:
    """Merge scan clouds into one list and voxel-downsample.

    ``voxel_m`` is ``VOXEL_LEAF_M`` (5 mm). ROI unproject only; no cloud topic.
    """

    merged: list[Vec3] = []
    for view in views:
        for point in view.points:
            mapped = _apply_cam_to_map(point, view.cam_to_map)
            if not all(math.isfinite(axis) for axis in mapped):
                continue
            merged.append(mapped)
    if not merged:
        return []
    if not math.isfinite(voxel_m) or voxel_m <= 0.0:
        return merged
    return _voxel_downsample(merged, voxel_m)


def _span_along(points: Sequence[Vec3], centroid: Vec3, axis: Vec3) -> float:
    dots = [_dot(_sub(point, centroid), axis) for point in points]
    return max(dots) - min(dots)


def _project_bbox(
    points: Sequence[Vec3],
    *,
    fx: float,
    fy: float,
    cx: float,
    cy: float,
    image_width: int,
    image_height: int,
) -> tuple[float, float, float, float] | None:
    us: list[float] = []
    vs: list[float] = []
    for point in points:
        z = point[2]
        if z <= 1e-6 or not math.isfinite(z):
            continue
        us.append(fx * point[0] / z + cx)
        vs.append(fy * point[1] / z + cy)
    if not us:
        return None
    left = min(max(min(us), 0.0), float(image_width))
    top = min(max(min(vs), 0.0), float(image_height))
    right = min(max(max(us), 0.0), float(image_width))
    bottom = min(max(max(vs), 0.0), float(image_height))
    width = right - left
    height = bottom - top
    if width <= 0.0 or height <= 0.0:
        return None
    return (
        left / float(image_width),
        top / float(image_height),
        width / float(image_width),
        height / float(image_height),
    )


def _iou(a: Mapping[str, object], box: tuple[float, float, float, float]) -> float:
    ax1 = float(a["x"])
    ay1 = float(a["y"])
    ax2 = ax1 + float(a["width"])
    ay2 = ay1 + float(a["height"])
    bx1, by1, bw, bh = box
    bx2 = bx1 + bw
    by2 = by1 + bh
    left = max(ax1, bx1)
    top = max(ay1, by1)
    right = min(ax2, bx2)
    bottom = min(ay2, by2)
    overlap = max(0.0, right - left) * max(0.0, bottom - top)
    if overlap <= 0.0:
        return 0.0
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bw) * max(0.0, bh)
    denom = area_a + area_b - overlap
    if denom <= 0.0:
        return 0.0
    return overlap / denom


def discover_objects(
    cloud: Sequence[Vec3],
    *,
    fx: float,
    fy: float,
    cx: float,
    cy: float,
    image_width: int,
    image_height: int,
    support: SupportPlane | None = None,
    floor_m: float = SEAT_FLOOR_M,
    eps_m: float = CLUSTER_EPS_M,
    min_points: int = MIN_SEGMENT_POINTS,
    max_width_m: float = GRIPPER_MAX_APERTURE_M,
) -> tuple[list[ObjectBlob], SupportPlane | None]:
    """Strip the table, DBSCAN the rest, keep clusters a parallel jaw can close."""

    plane = support if support is not None else fit_dominant_support(cloud)
    raised = list(cloud) if plane is None else points_above_support(cloud, plane, floor_m=floor_m)
    # Depth images are surfaces, not filled volumes: a 15 mm ball around a
    # 5 mm voxel rarely holds 50 neighbours. Connectivity uses a small core;
    # ``min_points`` still drops blobs smaller than a grasp segment.
    core = 4 if min_points > 4 else min_points
    groups = [
        group
        for group in cluster_euclidean(raised, eps_m=eps_m, min_points=core)
        if len(group) >= min_points
    ]
    blobs: list[ObjectBlob] = []
    for group in groups:
        centroid, axes = _pca(group)
        if centroid is None or axes is None:
            continue
        width = min(_span_along(group, centroid, axes[1]), _span_along(group, centroid, axes[2]))
        if width > max_width_m:
            continue
        box = _project_bbox(
            group,
            fx=fx,
            fy=fy,
            cx=cx,
            cy=cy,
            image_width=image_width,
            image_height=image_height,
        )
        if box is None:
            continue
        contact = project_point_onto_support(centroid, plane) if plane is not None else None
        blobs.append(
            ObjectBlob(
                index=len(blobs),
                centroid=centroid,
                support_surface_point=contact,
                grasp_width_m=width,
                box_xywh=box,
            )
        )
    return blobs, plane


def blobs_to_detection_fields(
    blobs: Sequence[ObjectBlob],
    *,
    stamp_sec: int,
    stamp_nanosec: int,
    start_index: int = 0,
    skip_boxes: Sequence[Mapping[str, object]] = (),
) -> list[dict[str, object]]:
    """Detection-shaped records. Labels are ``geometry:object_N`` (1-based)."""

    fields: list[dict[str, object]] = []
    serial = 0
    for blob in blobs:
        if any(_iou(existing, blob.box_xywh) >= 0.5 for existing in skip_boxes):
            continue
        serial += 1
        detection_id = f"{stamp_sec:d}.{stamp_nanosec:09d}:{start_index + len(fields):d}"
        x, y, width, height = blob.box_xywh
        fields.append(
            {
                "detection_id": detection_id,
                "label": f"{GEOMETRY_LABEL_PREFIX}{serial}",
                "confidence": 1.0,
                "x": x,
                "y": y,
                "width": width,
                "height": height,
                "has_position": True,
                "position": blob.centroid,
                "has_support_surface": blob.support_surface_point is not None,
                "support_surface_point": blob.support_surface_point,
            }
        )
    return fields


def geometry_detection_fields(
    depth: Sequence[Sequence[int]],
    *,
    depth_scale: float,
    fx: float,
    fy: float,
    cx: float,
    cy: float,
    image_width: int,
    image_height: int,
    stamp_sec: int,
    stamp_nanosec: int,
    start_index: int = 0,
    skip_boxes: Sequence[Mapping[str, object]] = (),
    views: Sequence[ScanView] | None = None,
) -> list[dict[str, object]]:
    """One depth image, or extra ``views``, to ``/rokey/detections`` records."""

    if views:
        cloud = integrate_views(views)
    else:
        cloud = integrate_views(
            [
                ScanView(
                    points=tuple(
                        _unproject_frame(
                            depth,
                            depth_scale=depth_scale,
                            fx=fx,
                            fy=fy,
                            cx=cx,
                            cy=cy,
                        )
                    )
                )
            ]
        )
    blobs, _plane = discover_objects(
        cloud,
        fx=fx,
        fy=fy,
        cx=cx,
        cy=cy,
        image_width=image_width,
        image_height=image_height,
    )
    return blobs_to_detection_fields(
        blobs,
        stamp_sec=stamp_sec,
        stamp_nanosec=stamp_nanosec,
        start_index=start_index,
        skip_boxes=skip_boxes,
    )
