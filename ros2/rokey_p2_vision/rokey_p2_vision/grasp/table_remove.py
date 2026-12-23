"""Support-plane strip before ``propose_grasps``. Not grasp geometry.

Full-frame sequential RANSAC picks a horizontal plane; the requested bbox
then keeps pixels that sit clearly above it (seed τ) or a thin bridge
(keep..τ) 4-connected to a seed. ``geometry.py`` never sees the table.

The millimetre thresholds are trial values from A1 bag replay, not a
locked spec. Live ``GetGraspCandidates`` always runs this step; a missing
overlapping plane leaves the original depth in place. The bag harness
fail-closes to ``[]`` on that same miss.
"""

from __future__ import annotations

import math
import random
from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from .geometry import (
    MIN_SEGMENT_POINTS,
    TOPDOWN_MIN_ABS_NZ,
    VOXEL_LEAF_M,
    _cross,
    _dot,
    _pca,
    _sub,
    _unit,
    _voxel_downsample,
)

Vec3 = tuple[float, float, float]

TABLE_VOXEL_M = VOXEL_LEAF_M
TABLE_RANSAC_ITERS = 200
TABLE_RANSAC_SEED = 0
TABLE_RANSAC_INLIER_M = 0.008
TABLE_MAX_PLANES = 4
TABLE_TAU_M = 0.005
TABLE_KEEP_M = 0.002
TABLE_RING_M = 0.040


@dataclass(frozen=True, slots=True)
class SupportPlane:
    normal: Vec3
    origin: Vec3
    inliers: tuple[Vec3, ...]

    @property
    def n_inliers(self) -> int:
        return len(self.inliers)

    @property
    def abs_nz(self) -> float:
        return abs(self.normal[2])


@dataclass(frozen=True, slots=True)
class TableRemoval:
    depth: list[list[int]]
    support: SupportPlane | None
    removed: int


def _box_xywh(box: object) -> tuple[float, float, float, float]:
    """YOLO bbox as ``(x, y, width, height)``. Dict or Detection-like attrs."""

    if isinstance(box, Mapping):
        return (
            float(box["x"]),
            float(box["y"]),
            float(box["width"]),
            float(box["height"]),
        )
    return (
        float(box.x),  # type: ignore[attr-defined]
        float(box.y),  # type: ignore[attr-defined]
        float(box.width),  # type: ignore[attr-defined]
        float(box.height),  # type: ignore[attr-defined]
    )


def roi_pixel_rect(
    detection: object, *, image_width: int, image_height: int
) -> tuple[int, int, int, int]:
    """``propose_grasps`` ``_roi_cloud`` 과 같은 floor/ceil bbox."""

    box_x, box_y, box_w, box_h = _box_xywh(detection)
    left = min(max(math.floor(box_x * image_width), 0), image_width)
    top = min(max(math.floor(box_y * image_height), 0), image_height)
    right = min(max(math.ceil((box_x + box_w) * image_width), 0), image_width)
    bottom = min(max(math.ceil((box_y + box_h) * image_height), 0), image_height)
    return left, top, right, bottom


def _plane_from_triplet(p0: Vec3, p1: Vec3, p2: Vec3) -> tuple[Vec3, Vec3] | None:
    normal = _unit(_cross(_sub(p1, p0), _sub(p2, p0)))
    if normal is None:
        return None
    return normal, p0


def _plane_dist(point: Vec3, normal: Vec3, origin: Vec3) -> float:
    return _dot(_sub(point, origin), normal)


def _unproject_frame(
    depth: Sequence[Sequence[int]],
    *,
    depth_scale: float,
    fx: float,
    fy: float,
    cx: float,
    cy: float,
) -> list[Vec3]:
    points: list[Vec3] = []
    for row, line in enumerate(depth):
        for col, raw in enumerate(line):
            try:
                raw_f = float(raw)
            except (TypeError, ValueError):
                continue
            if not math.isfinite(raw_f) or raw_f <= 0.0:
                continue
            z = raw_f * depth_scale
            if z <= 0.0 or not math.isfinite(z):
                continue
            u = col + 0.5
            v = row + 0.5
            points.append(((u - cx) * z / fx, (v - cy) * z / fy, z))
    return points


def _ransac_plane(
    points: Sequence[Vec3],
    rng: random.Random,
    *,
    iters: int,
    thresh: float,
    min_inliers: int,
) -> tuple[Vec3, Vec3, list[Vec3]] | None:
    n = len(points)
    if n < min_inliers or n < 3:
        return None
    best_count = 0
    best_normal: Vec3 | None = None
    best_origin: Vec3 | None = None
    for _ in range(iters):
        i, j, k = rng.sample(range(n), 3)
        fitted = _plane_from_triplet(points[i], points[j], points[k])
        if fitted is None:
            continue
        normal, origin = fitted
        count = 0
        for point in points:
            if abs(_plane_dist(point, normal, origin)) <= thresh:
                count += 1
        if count > best_count:
            best_count = count
            best_normal = normal
            best_origin = origin
    if best_normal is None or best_origin is None or best_count < min_inliers:
        return None
    seed_inliers = [
        point for point in points if abs(_plane_dist(point, best_normal, best_origin)) <= thresh
    ]
    centroid, axes = _pca(seed_inliers)
    if axes is None or centroid is None:
        return None
    normal = axes[0]
    if normal[2] > 0.0:
        normal = (-normal[0], -normal[1], -normal[2])
    inliers = [point for point in points if abs(_plane_dist(point, normal, centroid)) <= thresh]
    if len(inliers) < min_inliers:
        return None
    return normal, centroid, inliers


def sequential_support_planes(
    depth: Sequence[Sequence[int]],
    *,
    depth_scale: float,
    fx: float,
    fy: float,
    cx: float,
    cy: float,
    rng: random.Random | None = None,
    voxel_m: float = TABLE_VOXEL_M,
) -> list[SupportPlane]:
    """Full-frame sequential RANSAC. Call once per ``header.stamp``."""

    sampler = rng if rng is not None else random.Random(TABLE_RANSAC_SEED)
    cloud = _unproject_frame(depth, depth_scale=depth_scale, fx=fx, fy=fy, cx=cx, cy=cy)
    sampled = _voxel_downsample(cloud, voxel_m)
    remaining = list(sampled)
    planes: list[SupportPlane] = []
    min_inliers = MIN_SEGMENT_POINTS
    for _ in range(TABLE_MAX_PLANES):
        found = _ransac_plane(
            remaining,
            sampler,
            iters=TABLE_RANSAC_ITERS,
            thresh=TABLE_RANSAC_INLIER_M,
            min_inliers=min_inliers,
        )
        if found is None:
            break
        normal, origin, inliers = found
        planes.append(SupportPlane(normal=normal, origin=origin, inliers=tuple(inliers)))
        remaining = [
            point
            for point in remaining
            if abs(_plane_dist(point, normal, origin)) > TABLE_RANSAC_INLIER_M
        ]
        if len(remaining) < min_inliers:
            break
    return planes


def pick_support_plane(
    planes: Sequence[SupportPlane],
    detection: object,
    *,
    fx: float,
    fy: float,
    cx: float,
    cy: float,
    image_width: int,
    image_height: int,
    ring_m: float = TABLE_RING_M,
) -> SupportPlane | None:
    """Horizontal planes that overlap ROI or dilated ring; keep the farthest.

    Optical +Z is into the scene, so the table is farther than a gripper,
    box lid, or forearm that also looks horizontal and hits the dilated
    ring. Ranking by inlier count alone let a nearer plane win; seating
    then walked half that gap toward the camera — 50 mm of a 100 mm miss
    after #651 on the rig.
    """

    left, top, right, bottom = roi_pixel_rect(
        detection, image_width=image_width, image_height=image_height
    )
    if left >= right or top >= bottom:
        return None
    ranked: list[tuple[int, SupportPlane]] = []
    for plane in planes:
        if plane.abs_nz < TOPDOWN_MIN_ABS_NZ:
            continue
        z = plane.origin[2]
        if z <= 1e-6:
            continue
        margin_u = ring_m * fx / z
        margin_v = ring_m * fy / z
        dleft = left - margin_u
        dtop = top - margin_v
        dright = right + margin_u
        dbottom = bottom + margin_v
        overlap = False
        for point in plane.inliers:
            if point[2] <= 1e-6:
                continue
            u = fx * point[0] / point[2] + cx
            v = fy * point[1] / point[2] + cy
            if dleft <= u < dright and dtop <= v < dbottom:
                overlap = True
                break
        if overlap:
            ranked.append((plane.origin[2], plane.n_inliers, plane))
    if not ranked:
        return None
    ranked.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return ranked[0][2]


def subtract_support_from_roi(
    depth: Sequence[Sequence[int]],
    detection: object,
    *,
    support: SupportPlane,
    depth_scale: float,
    fx: float,
    fy: float,
    cx: float,
    cy: float,
    image_width: int,
    image_height: int,
    tau_m: float = TABLE_TAU_M,
    keep_m: float = TABLE_KEEP_M,
) -> tuple[list[list[int]], int]:
    """Zero ROI table pixels; keep a thin object that touches a raised seed.

    ``|d|≤τ`` per pixel ate the A1 monkeyspanner handle (a few millimetres
    above the mat) while the box ends survived. Pixels higher than ``τ`` are
    seeds. Pixels between ``keep`` and ``τ`` stay only if 4-connected to a
    seed. No seed means a uniformly thin ROI: keep every pixel above
    ``keep``. The dilated ring is not subtracted.
    """

    left, top, right, bottom = roi_pixel_rect(
        detection, image_width=image_width, image_height=image_height
    )
    # Only the bbox is rewritten. Cloning every row of a 1280×720 frame on
    # each GetGraspCandidates call copies ~0.9M cells the planner never reads.
    out = list(depth)
    for row in range(top, bottom):
        out[row] = list(out[row])
    roi_h = bottom - top
    roi_w = right - left
    if roi_h <= 0 or roi_w <= 0:
        return out, 0
    kind = [[0] * roi_w for _ in range(roi_h)]
    seeds: list[tuple[int, int]] = []
    for row in range(top, bottom):
        src = out[row]
        for col in range(left, right):
            try:
                raw_f = float(src[col])
            except (TypeError, ValueError):
                continue
            if not math.isfinite(raw_f) or raw_f <= 0.0:
                continue
            z = raw_f * depth_scale
            if z <= 0.0 or not math.isfinite(z):
                continue
            u = col + 0.5
            v = row + 0.5
            point = ((u - cx) * z / fx, (v - cy) * z / fy, z)
            dist = _plane_dist(point, support.normal, support.origin)
            if dist <= keep_m:
                continue
            lr = row - top
            lc = col - left
            if dist > tau_m:
                kind[lr][lc] = 2
                seeds.append((lr, lc))
            else:
                kind[lr][lc] = 1
    kept: set[tuple[int, int]] = set()
    if seeds:
        queue: deque[tuple[int, int]] = deque(seeds)
        kept.update(seeds)
        while queue:
            rr, cc = queue.popleft()
            for nr, nc in ((rr - 1, cc), (rr + 1, cc), (rr, cc - 1), (rr, cc + 1)):
                if nr < 0 or nc < 0 or nr >= roi_h or nc >= roi_w:
                    continue
                if (nr, nc) in kept or kind[nr][nc] == 0:
                    continue
                kept.add((nr, nc))
                queue.append((nr, nc))
    else:
        kept = {(rr, cc) for rr in range(roi_h) for cc in range(roi_w) if kind[rr][cc] != 0}
    removed = 0
    for row in range(top, bottom):
        src = out[row]
        for col in range(left, right):
            if src[col] == 0:
                continue
            if (row - top, col - left) not in kept:
                src[col] = 0
                removed += 1
    return out, removed


SEAT_FRACTION = 0.5
"""Where between the support and the visible top a grasp should sit.

Half. For a cylinder lying on a table the middle of what stands there is its
axis, which is what a parallel jaw closes around. It is not tuned: any other
fraction would be a preference nobody measured.
"""

SEAT_FLOOR_M = 0.005
"""Nearest the pads may be seated to the support.

Below this the fingers argue with the table rather than the object. Five
millimetres is the clearance the 09-09 contact probe kept while the surface was
still being found; it is a guard, not a measurement of the pads.

``punches_through_support`` reuses this same length as the signed-distance
tolerance: a hypothesis farther into the table than this is dropped before
``GraspCandidate`` is filled. Do not add a second millimetre constant.
"""


def _camera_facing_normal(plane: SupportPlane) -> Vec3:
    """Unit normal pointing toward the camera (optical ``nz < 0``).

    RANSAC does not promise a side. Optical +Z is into the scene, so the
    camera-facing side is the object side and the opposite side is through
    the table.
    """

    normal = plane.normal
    if normal[2] > 0.0:
        return (-normal[0], -normal[1], -normal[2])
    return normal


def project_point_onto_support(point: Vec3, plane: SupportPlane) -> Vec3:
    """Orthogonal (normal) projection of ``point`` onto ``plane``.

    Camera optical frame. ``q = p - n * ((p - origin) · n)``. A scalar Z
    would shear on a tilted fixture; the contact is a 3D point.

    This is not ``seat_point_on_support``: that walks a lid down to half
    standing height. The published contact sits on the plane itself.
    """

    signed = _plane_dist(point, plane.normal, plane.origin)
    return (
        point[0] - plane.normal[0] * signed,
        point[1] - plane.normal[1] * signed,
        point[2] - plane.normal[2] * signed,
    )


def punches_through_support(
    point: Vec3,
    plane: SupportPlane,
    *,
    floor_m: float = SEAT_FLOOR_M,
) -> bool:
    """True when ``point`` lies through the table beyond ``floor_m``.

    Signed distance uses the camera-facing normal: positive is the object
    side, negative is through the table (farther along optical +Z). A
    hypothesis on the far side by more than ``SEAT_FLOOR_M`` is dropped.
    RANSAC inlier noise inside that band is not a punch-through.
    """

    if floor_m < 0.0:
        raise ValueError("floor_m must not be negative")
    normal = _camera_facing_normal(plane)
    return _plane_dist(point, normal, plane.origin) < -floor_m


def fit_dominant_support(
    points: Sequence[Vec3],
    *,
    rng: random.Random | None = None,
    voxel_m: float = TABLE_VOXEL_M,
) -> SupportPlane | None:
    """Largest top-down plane in an already-unprojected cloud.

    Full-frame sequential RANSAC on a depth image is ``sequential_support_planes``.
    Accumulated scan views are a point list, so this fits once on the voxel
    cloud. ``|nz|`` below ``TOPDOWN_MIN_ABS_NZ`` is not a table.
    """

    sampled = _voxel_downsample(list(points), voxel_m)
    found = _ransac_plane(
        sampled,
        rng if rng is not None else random.Random(TABLE_RANSAC_SEED),
        iters=TABLE_RANSAC_ITERS,
        thresh=TABLE_RANSAC_INLIER_M,
        min_inliers=MIN_SEGMENT_POINTS,
    )
    if found is None:
        return None
    normal, origin, inliers = found
    if abs(normal[2]) < TOPDOWN_MIN_ABS_NZ:
        return None
    return SupportPlane(normal=normal, origin=origin, inliers=tuple(inliers))


def points_above_support(
    points: Sequence[Vec3],
    plane: SupportPlane,
    *,
    floor_m: float = SEAT_FLOOR_M,
) -> list[Vec3]:
    """Points on the camera side of ``plane`` by more than ``floor_m``.

    Reuses ``SEAT_FLOOR_M``. A new millimetre constant is not a table strip.
    """

    if floor_m < 0.0:
        raise ValueError("floor_m must not be negative")
    normal = _camera_facing_normal(plane)
    return [point for point in points if _plane_dist(point, normal, plane.origin) > floor_m]


def seat_point_on_support(
    point: Vec3,
    plane: SupportPlane,
    *,
    fraction: float = SEAT_FRACTION,
    floor_m: float = SEAT_FLOOR_M,
) -> Vec3:
    """Move a top-surface point down to the middle of what stands on the plane.

    Depth sees a lid, never a middle: every point in the ROI cloud is on the
    surface facing the camera, so a grasp built from that cloud is aimed at the
    top of the object rather than at the part a jaw can close around. Measured
    09-09 21:1x on the rig: candidate z 78.6 mm with the tool's own top at
    79.8 mm and its middle at 68.4 mm, and the round the app then ran closed to
    31.0 mm "with nothing held" - the pads had stopped above the tool.

    The support plane is the only other surface this pipeline knows, and the
    node has already found it to remove the table. The height above it is what
    stands there; half of that is the middle.

    Returns ``point`` unchanged when it is already at or under the plane, and
    never seats closer than ``floor_m`` to it - a flat object has no middle
    worth reaching for, and the pads must not be sent into the table.

    This is not the app's ``_PAD_CLEARANCE_M`` (3 mm). That value backs the
    pads off along the approach axis at DESCEND so the linkage does not hit
    the lid on the way in. Baking it into the seat would put the middle 3 mm
    too high again.
    """

    if not (0.0 < fraction <= 1.0):
        raise ValueError("fraction must be within (0, 1]")
    if floor_m < 0.0:
        raise ValueError("floor_m must not be negative")

    signed = _plane_dist(point, plane.normal, plane.origin)
    if signed == 0.0:
        return point
    # RANSAC does not promise which side the normal points to; take the one
    # the object is on and measure the standing height along it.
    toward_object = plane.normal if signed > 0.0 else tuple(-value for value in plane.normal)
    height = abs(signed)
    drop = min(height * fraction, height - floor_m)
    if drop <= 0.0:
        return point
    seated = (
        point[0] - toward_object[0] * drop,
        point[1] - toward_object[1] * drop,
        point[2] - toward_object[2] * drop,
    )
    # Optical +Z is into the scene. A table under the object is farther than
    # the lid, so a real seat increases z. Walking toward a nearer plane
    # decreases z — toward the camera, which is world-up for a downward
    # eye-in-hand — and half of a 100 mm gap is the 50 mm hover seen after
    # #651 when that nearer plane won.
    if seated[2] + 1e-12 < point[2]:
        return point
    return seated


def apply_table_removal(
    depth: Sequence[Sequence[int]],
    detection: object,
    *,
    depth_scale: float,
    fx: float,
    fy: float,
    cx: float,
    cy: float,
    image_width: int,
    image_height: int,
    planes: Sequence[SupportPlane] | None = None,
    rng: random.Random | None = None,
    voxel_m: float = TABLE_VOXEL_M,
) -> TableRemoval:
    found = (
        list(planes)
        if planes is not None
        else sequential_support_planes(
            depth,
            depth_scale=depth_scale,
            fx=fx,
            fy=fy,
            cx=cx,
            cy=cy,
            rng=rng,
            voxel_m=voxel_m,
        )
    )
    support = pick_support_plane(
        found,
        detection,
        fx=fx,
        fy=fy,
        cx=cx,
        cy=cy,
        image_width=image_width,
        image_height=image_height,
    )
    if support is None:
        return TableRemoval(depth=[list(row) for row in depth], support=None, removed=0)
    cleaned, removed = subtract_support_from_roi(
        depth,
        detection,
        support=support,
        depth_scale=depth_scale,
        fx=fx,
        fy=fy,
        cx=cx,
        cy=cy,
        image_width=image_width,
        image_height=image_height,
    )
    return TableRemoval(depth=cleaned, support=support, removed=removed)


def format_table_report(removal: TableRemoval) -> list[str]:
    if removal.support is None:
        return ["    table=none — no overlapping horizontal support; fail-closed []"]
    plane = removal.support
    return [
        f"    table=ok n={plane.n_inliers} |nz|={plane.abs_nz:.2f} "
        f"z={plane.origin[2]:.3f} m removed={removal.removed} "
        f"tau={TABLE_TAU_M * 1000:.0f} mm keep={TABLE_KEEP_M * 1000:.0f} mm"
    ]
