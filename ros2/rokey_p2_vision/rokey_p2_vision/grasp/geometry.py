"""Grasp geometry (Track B). ROS- and detector-SDK free.

``propose_grasps`` is the grasp-search entry. ``box_top_point`` is the
place-target rim helper. Failures return ``[]`` / ``None``; they never
invent a pose at the camera origin. RG2 numbers are module constants, not
``GraspRegion`` fields. Doosan ``posx``/ZYZ and hand-eye stay outside.

v1 *search* is skeleton + 180° occupancy diameters with a 40 mm handle inset
for T/Y and thick-thin bars (see ``asymmetric.py``). PCA-band helpers below
remain for occupancy, bag reports, and unit tests of the old 1D path.

Locked v1 decisions (pose / occupancy / RG2 numbers):
- ``n-hat`` is the outward (air) normal; approach is ``-n-hat``.
- Depth window is object-inside ``-h <= n1 <= 0``. Min bite ``l`` is 15 mm.
- ``TCP_Offset`` is an insert from the visible lid along ``-n-hat``, not a
  camera or flange transform. v1 inserts ``h/2`` (half the finger tip).
- PassThrough Z is omitted (bbox is the ROI). A RANSAC support plane
  inside that bbox is stripped when a raised cluster remains, so table
  height cannot slide into grasp Z. No ``PointCloud2`` topic.
- Side faces are dropped so remaining segments are top-down (``|nz|`` large).
- Contact quality is the signed slope sum of the silhouette inside a pad-sized
  neighborhood of each finger contact. A vertex against a face nets near 0°
  (slopes cancel). A one-sided ramp does not. Opposing tapers (a cone) keep
  opposite signs; if both exceed ``WEDGE_PAIR_MIN_RAD`` the included opening
  ``|θL| + |θR|`` is the steepness, not ``max(|θL|, |θR|)`` and not the raw
  product (radians would under-penalize). A ramp against a near-flat face
  stays ``max``. Parallel shear keeps the same sign, so only the larger face
  counts. This is a 2D outline proxy, not a measured 3D finger contact.
- Concave top-down silhouettes are split into convex pieces (ear clip +
  Hertel–Mehlhorn). Occupancy is not blurred: a depth/close filter fills
  the crotch between plier handles. Grid jags are dropped only when a
  reflex is both shallow and sits on a short occupancy edge. A long-legged
  reflex (pliers, T/L/U) still triggers a split even if poly/hull ≥ 0.85.
  Cut edges are not contacts. Sibling pieces stay obstacles.
  Finger centres must sit in occupancy-free cells reachable from the map
  border. The voxel leaf is already ~``e/2``, so an extra grid dilation would
  block every valid finger pose. Decomposition failure is fail-closed ``[]``.
  If every piece yields no hypothesis, adjacent pieces are merged one cut at
  a time and searched again. ``a`` stations are stepped at the voxel leaf so
  a kite/diamond waist is not skipped by the finger-thickness stride.
- Region-grow faces and convex pieces are searched nearest the ROI-cloud
  XY centroid first. Rank is still quality, then that same distance.
- Quality is ``0.5*align + 0.3*density + 0.3*width_margin + 0.15*com_prox``
  plus ``depth_bonus``. Rank uses the unclamped sum; the stored ``quality``
  is clipped to ``[0, 1]``. ``density`` is occupancy of the grasp band
  (real points / expected XY cells ``(width/leaf)*(e/leaf)``), not raw
  count, then blended toward ``FILLED_DENSITY`` (0.1) by the fraction of
  occupancy cells between the fingers that hole-fill invented. Occupancy
  fill stays for collision and convex split. ``com_prox`` is 1 at the
  whole-object (ROI-cloud) XY centroid and 0 at its farthest in-plane
  point, not each convex piece. Every convex piece is searched; candidates
  from all pieces are pooled and ranked by quality (then distance to that
  same centroid). A shallow reflex whose adjacent edges are nearly
  collinear is a shaft stair or depth nick, not a plier/T crotch; it does
  not split a bar. After Hertel–Mehlhorn, a cut-adjacent fragment whose
  centroid lies along the larger piece's principal axis, and whose own
  axis agrees when it is large enough for a stable PCA, is a shaft stub
  or a 50/50 shaft split — not a T/L/V crotch — and is merged back.
"""

from __future__ import annotations

import math
import operator
import random
from collections import defaultdict, deque
from collections.abc import Sequence
from typing import Any

from .asymmetric import FAT_HANDLE_LABELS, HANDLE_INSET_M, search_asymmetric
from .thick_segment import thick_run
from .types import GraspHypothesis, GraspRegion

# OnRobot RG2 tip CAD (mm → m). Spec sheet images are not in git.
GRIPPER_MAX_APERTURE_M = 0.11
FINGER_WIDTH_M = 0.0202
FINGER_THICKNESS_M = 0.0114
FINGER_LENGTH_M = 0.0298
GRASP_INSERT_M = FINGER_LENGTH_M / 2.0
"""TCP offset from the visible lid along ``-n-hat`` (into the object).

Half the finger-tip length. Not half the object's standing height on the
table (that was the node's plane seat) and not ``grasp_z_offset_m`` (pad
back-off along approach after the pose is already chosen).
"""
MIN_GRASP_DEPTH_M = 0.015
CLEARANCE_GAP_M = 0.025

VOXEL_LEAF_M = 0.005
# Trial millimetres from table_remove (A1 bag). ROI-only; no full-frame cloud.
ROI_SUPPORT_RANSAC_ITERS = 200
ROI_SUPPORT_RANSAC_SEED = 0
ROI_SUPPORT_INLIER_M = 0.008
ROI_SUPPORT_TAU_M = 0.005
# Grid-staircase reflex: shallow indent *and* a short adjacent edge.
# Indent-only drop ate long-legged plier crotches (~6 mm with 15 mm legs).
SHALLOW_REFLEX_M = 1.75 * VOXEL_LEAF_M
GRID_EDGE_M = 2.5 * VOXEL_LEAF_M
# Turn smaller than this with a shallow indent is a collinear shaft jog.
COLLINEAR_TURN_RAD = math.radians(25.0)
NEIGHBOR_RADIUS_M = 0.015
NORMAL_K = 20
THETA_LOW_RAD = math.radians(15.0)
THETA_HIGH_RAD = math.radians(45.0)
EDGE_RATIO_K = 0.4
MIN_SEGMENT_POINTS = 50
# Recommended v1 top-down: keep faces whose normal is along the camera Z axis.
TOPDOWN_MIN_ABS_NZ = math.cos(math.radians(45.0))
# Net contact-patch tilt vs ``f``. Not a locked spec-sheet number.
MAX_CONTACT_ANGLE_RAD = math.radians(30.0)
# Both faces must slope at least this much, with opposite sign, before the
# included opening ``|θL| + |θR|`` is used. A ramp against a near-flat face
# stays ``max(|θL|, |θR|)``.
WEDGE_PAIR_MIN_RAD = math.radians(10.0)
# Pad neighborhood around each contact; same length as finger thickness ``e``.
CONTACT_RADIUS_M = FINGER_THICKNESS_M
ALIGN_WEIGHT = 0.5
DENSITY_WEIGHT = 0.3
WIDTH_MARGIN_WEIGHT = 0.3
# Additive lift-stability term. Does not change ``WIDTH_MARGIN_WEIGHT``.
COM_PROX_WEIGHT = 0.15
DEPTH_BONUS = 0.15
# Below this many points the small fragment's PCA is too noisy; only the
# centroid offset against the larger piece's axis is used.
STUB_PCA_MIN_POINTS = 8
# Density floor for the hole-filled fraction of a grasp band.
FILLED_DENSITY = 0.1
MAX_HYPOTHESES = 32
MIN_PIECE_POINTS = 12
_EPS = 1e-12

Vec2 = tuple[float, float]
Vec3 = tuple[float, float, float]


def propose_grasps(req: GraspRegion) -> list[GraspHypothesis]:
    """Return grasp hypotheses for one already-selected ROI.

    An empty list means no candidate. This function does not select instances,
    check stamps, or truncate to ``max_candidates``.
    """

    cloud = _roi_cloud(req)
    if cloud is None:
        return []
    cloud = _strip_roi_support(cloud)
    if len(cloud) < MIN_SEGMENT_POINTS:
        return []
    cloud = _voxel_downsample(cloud, VOXEL_LEAF_M)
    if len(cloud) < MIN_SEGMENT_POINTS:
        return []
    occupied = _segment_occupancy(cloud)
    if len(occupied) < 2:
        return []
    z_of = _cell_median_z(cloud)
    zs = [point[2] for point in cloud]
    fallback_z = sorted(zs)[len(zs) // 2]
    _policy, grasps = search_asymmetric(
        occupied,
        voxel_m=VOXEL_LEAF_M,
        max_aperture_m=GRIPPER_MAX_APERTURE_M,
        handle_inset_m=HANDLE_INSET_M,
        fat_handle=str(req.label) in FAT_HANDLE_LABELS,
        end_clearance_m=FINGER_THICKNESS_M / 2.0,
        max_keep=None,
    )
    grasps = _prefer_thick(grasps, occupied)
    reachable = _reachable_free(occupied)
    found: list[GraspHypothesis] = []
    for item in grasps:
        hyp = _antipodal_to_hypothesis(item, z_of.get(item.cell, fallback_z), cloud)
        if hyp is None or not _fingers_in_free_space(hyp, occupied, reachable):
            continue
        found.append(hyp)
        if len(found) == MAX_HYPOTHESES:
            break
    return found


THICK_MIN_WIDTH_M = 0.018
"""Cross-section below which a grasp cannot be judged, let alone held.

The gripper's own empty close settles at 8.8-9.0 mm on this rig (09-09, 40 N),
which puts the grip judgment floor at 11.2 mm: closing narrower than that reads
exactly like closing on nothing. This floor sits above it, and below the
thinnest real handle measured here — the 09-09 screwdriver profiled 13-17 mm
across its neck and 22-30 mm across its handle, and the planner was choosing
the neck. Set below 11.2 mm this stops meaning anything.
"""


def _prefer_thick(grasps: list[Any], occupied: Any) -> list[Any]:
    """Keep only grasps standing on a run the gripper can actually feel.

    Fail-open on purpose. A tool that is thin end to end (a bolt, a nail) has no
    thick run, and this returns the ranking untouched rather than nominating the
    least-thin part of it; the same happens when the thick run holds no proposed
    grasp. What it removes is the case measured on 09-09: a handle is present,
    and the chosen station sits on the 8 mm shaft beside it.
    """

    run = thick_run(occupied, voxel_m=VOXEL_LEAF_M, min_width_m=THICK_MIN_WIDTH_M)
    if run is None:
        return grasps
    cells, _centre_m, _width_m = run
    kept = [grasp for grasp in grasps if getattr(grasp, "cell", None) in cells]
    return kept or grasps


def _cell_median_z(cloud: list[Vec3]) -> dict[tuple[int, int], float]:
    """Visible-surface z per XY cell. The insert along ``-n-hat`` is applied
    after this, in ``_antipodal_to_hypothesis``.

    Depth never sees the underside. Camera optical ``z - width/2`` would move
    *toward the camera* — the opposite of walking into the object. Pad
    clearance (``_PAD_CLEARANCE_M``) is a later approach back-off, not a
    second insert.
    """

    buckets: dict[tuple[int, int], list[float]] = defaultdict(list)
    for point in cloud:
        buckets[_xy_cell(point)].append(point[2])
    out: dict[tuple[int, int], float] = {}
    for cell, values in buckets.items():
        ordered = sorted(values)
        out[cell] = ordered[len(ordered) // 2]
    return out


def _antipodal_to_hypothesis(grasp: Any, z_m: float, cloud: list[Vec3]) -> GraspHypothesis | None:
    lid = (grasp.center[0], grasp.center[1], z_m)
    normal = _surface_normal_at(cloud, lid)
    close = (math.cos(grasp.theta), math.sin(grasp.theta), 0.0)
    major = (-math.sin(grasp.theta), math.cos(grasp.theta), 0.0)
    # Occupancy search is top-down; close × major is camera +Z. The insert
    # still follows the local lid normal so a tilted face walks into the
    # object rather than along the camera axis.
    approach = (0.0, 0.0, 1.0)
    xyzw = _orthonormal_pose(close, major, approach)
    if xyzw is None:
        return None
    return GraspHypothesis(
        xyz=_insert_along_inward_normal(lid, normal),
        xyzw=xyzw,
        width_m=grasp.width_m,
        quality=min(1.0, grasp.quality),
    )


def _surface_normal_at(cloud: list[Vec3], point: Vec3) -> Vec3:
    """Outward (air) normal at ``point``.

    Camera optical +Z is into the scene, so a lid facing the camera has
    ``n_z < 0``. A neighborhood that is too small, or not top-down, falls
    back to camera ``-Z``: v1 search is occupancy from above, and a
    sideways PCA axis would walk the insert off the object.
    """

    fallback = (0.0, 0.0, -1.0)
    if len(cloud) < 3:
        return fallback
    ranked = [(_dist2(point, other), other) for other in cloud]
    ranked.sort()
    neighbors = [other for _, other in ranked[:NORMAL_K]]
    if len(neighbors) < 3:
        return fallback
    _, axes = _pca(neighbors)
    if axes is None:
        return fallback
    normal = axes[0]
    if normal[2] > 0.0:
        normal = (-normal[0], -normal[1], -normal[2])
    if abs(normal[2]) < TOPDOWN_MIN_ABS_NZ:
        return fallback
    return normal


def _insert_along_inward_normal(lid: Vec3, normal: Vec3) -> Vec3:
    """Walk ``GRASP_INSERT_M`` from the lid along ``-n-hat`` (into the object)."""

    return (
        lid[0] - normal[0] * GRASP_INSERT_M,
        lid[1] - normal[1] * GRASP_INSERT_M,
        lid[2] - normal[2] * GRASP_INSERT_M,
    )


def _roi_cloud(req: GraspRegion) -> list[Vec3] | None:
    try:
        scale = float(req.depth_scale)
        fx = float(req.fx)
        fy = float(req.fy)
        cx = float(req.cx)
        cy = float(req.cy)
        box_x = float(req.x)
        box_y = float(req.y)
        box_w = float(req.width)
        box_h = float(req.height)
        frame_w = operator.index(req.image_width)
        frame_h = operator.index(req.image_height)
    except (TypeError, ValueError):
        return None
    if not all(
        math.isfinite(value) for value in (scale, fx, fy, cx, cy, box_x, box_y, box_w, box_h)
    ):
        return None
    if scale <= 0.0 or fx <= 0.0 or fy <= 0.0 or frame_w <= 0 or frame_h <= 0:
        return None
    if box_w <= 0.0 or box_h <= 0.0:
        return None

    try:
        depth_h, depth_w = _depth_shape(req.depth)
    except ValueError:
        return None
    if (depth_h, depth_w) != (frame_h, frame_w):
        return None

    left = min(max(math.floor(box_x * frame_w), 0), frame_w)
    top = min(max(math.floor(box_y * frame_h), 0), frame_h)
    right = min(max(math.ceil((box_x + box_w) * frame_w), 0), frame_w)
    bottom = min(max(math.ceil((box_y + box_h) * frame_h), 0), frame_h)
    if left >= right or top >= bottom:
        return None

    points: list[Vec3] = []
    depth = req.depth
    for row in range(top, bottom):
        for col in range(left, right):
            try:
                raw = float(depth[row][col])  # type: ignore[index]
            except (IndexError, KeyError, TypeError, ValueError):
                return None
            # Aligned D435i holes are 0. A single NaN/negative sample is the
            # same absence, not a reason to throw away the rest of the ROI
            # (GetDetectionPose already skips 0 when taking a median).
            if not math.isfinite(raw) or raw <= 0.0:
                continue
            z = raw * scale
            if z <= 0.0 or not math.isfinite(z):
                continue
            u = col + 0.5
            v = row + 0.5
            points.append(((u - cx) * z / fx, (v - cy) * z / fy, z))
    if not points:
        return None
    return points


def box_top_point(req: GraspRegion, *, nearest_percent: float = 5.0) -> Vec3 | None:
    """3D rim point for a place-target (box) ROI, camera optical frame.

    Optical +Z is depth into the scene, not gravity height. The open-box
    rim is nearer than the interior floor, so the representative point is
    the centroid of the nearest ``nearest_percent`` of the ROI cloud
    (5th percentile of Z). The far tail of depth is the floor, not the rim.

    ROI unproject only. No ``PointCloud2``, no TF, no ``base_link``.
    """

    if not math.isfinite(nearest_percent) or not (0.0 < nearest_percent <= 100.0):
        return None
    cloud = _roi_cloud(req)
    if cloud is None:
        return None
    ordered_z = sorted(point[2] for point in cloud)
    cutoff = _percentile_nearest(ordered_z, nearest_percent)
    rim = [point for point in cloud if point[2] <= cutoff]
    if not rim:
        return None
    count = float(len(rim))
    return (
        sum(point[0] for point in rim) / count,
        sum(point[1] for point in rim) / count,
        sum(point[2] for point in rim) / count,
    )


def _percentile_nearest(ordered: Sequence[float], percent: float) -> float:
    """Nearest-rank percentile of an already-sorted sequence."""

    length = len(ordered)
    if length == 0:
        raise ValueError("empty sample")
    rank = math.ceil(percent / 100.0 * length)
    return ordered[min(length, max(1, rank)) - 1]


def _plane_from_triplet(p0: Vec3, p1: Vec3, p2: Vec3) -> tuple[Vec3, Vec3] | None:
    normal = _unit(_cross(_sub(p1, p0), _sub(p2, p0)))
    if normal is None:
        return None
    return normal, p0


def _ransac_horizontal_plane(
    points: Sequence[Vec3],
    rng: random.Random,
    *,
    iters: int,
    thresh: float,
    min_inliers: int,
) -> tuple[Vec3, Vec3] | None:
    """Dominant top-down plane in an already-unprojected ROI cloud."""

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
            if abs(_dot(_sub(point, origin), normal)) <= thresh:
                count += 1
        if count > best_count:
            best_count = count
            best_normal = normal
            best_origin = origin
    if best_normal is None or best_origin is None or best_count < min_inliers:
        return None
    seed = [point for point in points if abs(_dot(_sub(point, best_origin), best_normal)) <= thresh]
    centroid, axes = _pca(seed)
    if axes is None or centroid is None:
        return None
    normal = axes[0]
    if normal[2] > 0.0:
        normal = (-normal[0], -normal[1], -normal[2])
    if abs(normal[2]) < TOPDOWN_MIN_ABS_NZ:
        return None
    inliers = [point for point in points if abs(_dot(_sub(point, centroid), normal)) <= thresh]
    if len(inliers) < min_inliers:
        return None
    return normal, centroid


def _strip_roi_support(cloud: list[Vec3]) -> list[Vec3]:
    """Drop the ROI table plane when a raised object cluster remains.

    Full-frame RANSAC lives in ``table_remove``. This is the bbox-only
    backup: mixed table+object clouds have put table height into grasp Z
    by 19 mm+. A single-plane ROI (object-only bbox) is left unchanged —
    stripping it would delete the object. No ``PointCloud2``.
    """

    if len(cloud) < MIN_SEGMENT_POINTS * 2:
        return cloud
    sampled = _voxel_downsample(cloud, VOXEL_LEAF_M)
    fitted = _ransac_horizontal_plane(
        sampled,
        random.Random(ROI_SUPPORT_RANSAC_SEED),
        iters=ROI_SUPPORT_RANSAC_ITERS,
        thresh=ROI_SUPPORT_INLIER_M,
        min_inliers=MIN_SEGMENT_POINTS,
    )
    if fitted is None:
        return cloud
    normal, origin = fitted
    inlier_n = 0
    raised = 0
    farther = 0
    kept: list[Vec3] = []
    lid: list[Vec3] = []
    for point in cloud:
        dist = _dot(_sub(point, origin), normal)
        if abs(dist) <= ROI_SUPPORT_INLIER_M:
            inlier_n += 1
            lid.append(point)
            continue
        if dist > ROI_SUPPORT_TAU_M:
            raised += 1
            kept.append(point)
        elif dist < -ROI_SUPPORT_TAU_M:
            farther += 1
        else:
            kept.append(point)
    if raised >= MIN_SEGMENT_POINTS and inlier_n >= MIN_SEGMENT_POINTS:
        return kept if len(kept) >= MIN_SEGMENT_POINTS else cloud
    if farther >= MIN_SEGMENT_POINTS and inlier_n >= MIN_SEGMENT_POINTS:
        return lid if len(lid) >= MIN_SEGMENT_POINTS else cloud
    return cloud


def _depth_shape(depth: object) -> tuple[int, int]:
    shape = getattr(depth, "shape", None)
    if shape is not None:
        if len(shape) != 2:
            raise ValueError("depth must be two-dimensional")
        return operator.index(shape[0]), operator.index(shape[1])
    if isinstance(depth, (str, bytes)) or not isinstance(depth, Sequence):
        raise ValueError("depth must be a rectangular 2D array")
    height = len(depth)
    if height == 0:
        return 0, 0
    width = len(depth[0])  # type: ignore[arg-type]
    if any(len(row) != width for row in depth):  # type: ignore[arg-type]
        raise ValueError("depth must be a rectangular 2D array")
    return height, width


def _voxel_downsample(points: list[Vec3], leaf: float) -> list[Vec3]:
    buckets: dict[tuple[int, int, int], list[Vec3]] = defaultdict(list)
    inv = 1.0 / leaf
    for point in points:
        key = (math.floor(point[0] * inv), math.floor(point[1] * inv), math.floor(point[2] * inv))
        buckets[key].append(point)
    downsampled: list[Vec3] = []
    for group in buckets.values():
        n = float(len(group))
        downsampled.append(
            (
                sum(p[0] for p in group) / n,
                sum(p[1] for p in group) / n,
                sum(p[2] for p in group) / n,
            )
        )
    return downsampled


def cluster_euclidean(
    points: Sequence[Vec3],
    *,
    eps_m: float,
    min_points: int = MIN_SEGMENT_POINTS,
) -> list[list[Vec3]]:
    """DBSCAN in metres. Numpy-free, class-agnostic.

    ``eps_m`` is the neighbour radius. A cluster smaller than ``min_points``
    is noise. Grasp search does not call this; blob discovery does.
    """

    cloud = list(points)
    count = len(cloud)
    if count < min_points or not math.isfinite(eps_m) or eps_m <= 0.0 or min_points < 1:
        return []
    eps2 = eps_m * eps_m
    neighbours: list[list[int]] = [[] for _ in range(count)]
    for i in range(count):
        for j in range(i + 1, count):
            if _dist2(cloud[i], cloud[j]) <= eps2:
                neighbours[i].append(j)
                neighbours[j].append(i)
    visited = [False] * count
    clustered = [False] * count
    groups: list[list[Vec3]] = []
    for index in range(count):
        if visited[index]:
            continue
        visited[index] = True
        if len(neighbours[index]) + 1 < min_points:
            continue
        members = [index]
        clustered[index] = True
        seed = list(neighbours[index])
        cursor = 0
        while cursor < len(seed):
            other = seed[cursor]
            cursor += 1
            if not visited[other]:
                visited[other] = True
                if len(neighbours[other]) + 1 >= min_points:
                    seed.extend(neighbours[other])
            if not clustered[other]:
                clustered[other] = True
                members.append(other)
        if len(members) >= min_points:
            groups.append([cloud[item] for item in members])
    return groups


def _estimate_normals(points: list[Vec3], k: int) -> list[Vec3 | None]:
    normals: list[Vec3 | None] = []
    for index in range(len(points)):
        neighbors = _k_nearest(points, index, k)
        if len(neighbors) < 3:
            normals.append(None)
            continue
        _, axes = _pca(neighbors)
        if axes is None:
            normals.append(None)
            continue
        normal = axes[0]
        # Visible faces point toward the camera (optical -Z of the surface).
        if normal[2] > 0.0:
            normal = (-normal[0], -normal[1], -normal[2])
        normals.append(normal)
    return normals


def _k_nearest(points: list[Vec3], index: int, k: int) -> list[Vec3]:
    origin = points[index]
    ranked: list[tuple[float, int]] = []
    for other, point in enumerate(points):
        if other == index:
            continue
        ranked.append((_dist2(origin, point), other))
    ranked.sort()
    return [points[other] for _, other in ranked[:k]]


def _region_grow(points: list[Vec3], normals: list[Vec3 | None]) -> list[list[int]]:
    n = len(points)
    neighbors = _radius_neighbors(points, NEIGHBOR_RADIUS_M)
    cos_low = math.cos(THETA_LOW_RAD)
    cos_high = math.cos(THETA_HIGH_RAD)
    is_edge = [False] * n
    for i, normal in enumerate(normals):
        if normal is None or not neighbors[i]:
            continue
        sharp = 0
        counted = 0
        for j in neighbors[i]:
            other = normals[j]
            if other is None:
                continue
            counted += 1
            if _dot(normal, other) < cos_high:
                sharp += 1
        if counted and sharp / counted > EDGE_RATIO_K:
            is_edge[i] = True

    labels = [-1] * n
    current = 0
    for seed in range(n):
        if labels[seed] != -1 or normals[seed] is None:
            continue
        labels[seed] = current
        queue: deque[int] = deque([seed])
        while queue:
            i = queue.popleft()
            ni = normals[i]
            if ni is None:
                continue
            for j in neighbors[i]:
                nj = normals[j]
                if nj is None:
                    continue
                align = min(1.0, max(-1.0, _dot(ni, nj)))
                if align < cos_high:
                    continue
                if labels[j] != -1:
                    continue
                labels[j] = current
                mid_angle = align <= cos_low
                if not (mid_angle and is_edge[i]):
                    queue.append(j)
        current += 1

    groups: dict[int, list[int]] = defaultdict(list)
    for index, label in enumerate(labels):
        if label >= 0:
            groups[label].append(index)
    return [group for group in groups.values() if len(group) >= MIN_SEGMENT_POINTS]


def _radius_neighbors(points: list[Vec3], radius: float) -> list[list[int]]:
    r2 = radius * radius
    neighbors: list[list[int]] = [[] for _ in points]
    for i, pi in enumerate(points):
        for j in range(i + 1, len(points)):
            if _dist2(pi, points[j]) <= r2:
                neighbors[i].append(j)
                neighbors[j].append(i)
    return neighbors


def _order_groups_by_com(cloud: list[Vec3], groups: list[list[int]], com: Vec3) -> list[list[int]]:
    """Nearest XY centroid to ``com`` first. Stable for equal distance."""

    def key(indices: list[int]) -> float:
        centroid = _centroid([cloud[i] for i in indices])
        if centroid is None:
            return math.inf
        dx = centroid[0] - com[0]
        dy = centroid[1] - com[1]
        return dx * dx + dy * dy

    return sorted(groups, key=key)


def _handles_for_decomposed(
    cloud: list[Vec3], indices: list[int], whole_com: Vec3
) -> list[GraspHypothesis]:
    segment = [cloud[i] for i in indices]
    centroid, axes = _pca(segment)
    if axes is None or centroid is None:
        return []
    normal, _major, _minor = axes
    if abs(normal[2]) < TOPDOWN_MIN_ABS_NZ:
        return []

    occupancy = _segment_occupancy(segment)
    if not occupancy:
        return []
    reachable = _reachable_free(occupancy)
    pieces, cuts = _convex_decompose_xy(cloud, indices)
    if not pieces:
        return []
    object_span = _xy_radius(whole_com, cloud)
    pieces = _order_groups_by_com(cloud, pieces, whole_com)
    found = _collect_piece_handles(
        cloud, pieces, cuts, occupancy, reachable, whole_com, object_span
    )
    if found:
        return found
    return _merge_pieces_and_search(
        cloud, pieces, cuts, occupancy, reachable, whole_com, object_span
    )


def _collect_piece_handles(
    cloud: list[Vec3],
    pieces: list[list[int]],
    cuts: list[tuple[Vec2, Vec2]],
    occupancy: set[tuple[int, int]],
    reachable: set[tuple[int, int]],
    whole_com: Vec3,
    object_span: float,
) -> list[GraspHypothesis]:
    found: list[GraspHypothesis] = []
    for piece in _order_groups_by_com(cloud, pieces, whole_com):
        if len(piece) < MIN_PIECE_POINTS:
            continue
        for hyp in _handles_for_segment(cloud, piece, whole_com, object_span):
            if _contact_hits_cuts(hyp, cuts):
                continue
            if not _fingers_in_free_space(hyp, occupancy, reachable):
                continue
            found.append(hyp)
    return found


def _merge_pieces_and_search(
    cloud: list[Vec3],
    pieces: list[list[int]],
    cuts: list[tuple[Vec2, Vec2]],
    occupancy: set[tuple[int, int]],
    reachable: set[tuple[int, int]],
    whole_com: Vec3,
    object_span: float,
) -> list[GraspHypothesis]:
    work = [list(piece) for piece in pieces]
    work_cuts = list(cuts)
    guard = len(work)
    while len(work) > 1 and guard > 0:
        guard -= 1
        pair = _next_merge_pair(cloud, work, work_cuts)
        if pair is None:
            ranked = sorted(range(len(work)), key=lambda index: len(work[index]))
            i, j = ranked[0], ranked[1]
            cut_i = -1
        else:
            i, j, cut_i = pair
        merged = work[i] + work[j]
        work = [piece for index, piece in enumerate(work) if index not in (i, j)]
        work.append(merged)
        if 0 <= cut_i < len(work_cuts):
            work_cuts = [cut for index, cut in enumerate(work_cuts) if index != cut_i]
        found = _collect_piece_handles(
            cloud, work, work_cuts, occupancy, reachable, whole_com, object_span
        )
        if found:
            return found
    return []


def _next_merge_pair(
    cloud: list[Vec3],
    pieces: list[list[int]],
    cuts: list[tuple[Vec2, Vec2]],
) -> tuple[int, int, int] | None:
    thresh = VOXEL_LEAF_M * 1.5
    best: tuple[float, int, int, int] | None = None
    for cut_i, (a, b) in enumerate(cuts):
        owners: list[int] = []
        for piece_i, piece in enumerate(pieces):
            for index in piece:
                point = cloud[index]
                if _dist_point_seg((point[0], point[1]), a, b) <= thresh:
                    owners.append(piece_i)
                    break
        unique: list[int] = []
        for owner in owners:
            if owner not in unique:
                unique.append(owner)
        if len(unique) < 2:
            continue
        cut_len = math.hypot(a[0] - b[0], a[1] - b[1])
        cand = (cut_len, unique[0], unique[1], cut_i)
        if best is None or cand < best:
            best = cand
    if best is None:
        return None
    return (best[1], best[2], best[3])


def _centroid_xy(points: list[Vec3]) -> tuple[float, float]:
    n = float(len(points))
    return (sum(p[0] for p in points) / n, sum(p[1] for p in points) / n)


def _principal_axis_xy(points: list[Vec3]) -> tuple[float, float]:
    n = float(len(points))
    if n < 2.0:
        return (1.0, 0.0)
    mx = sum(p[0] for p in points) / n
    my = sum(p[1] for p in points) / n
    cxx = cxy = cyy = 0.0
    for point in points:
        dx = point[0] - mx
        dy = point[1] - my
        cxx += dx * dx
        cxy += dx * dy
        cyy += dy * dy
    diff = cxx - cyy
    disc = math.sqrt(max(0.0, diff * diff + 4.0 * cxy * cxy))
    l1 = 0.5 * (cxx + cyy + disc)
    vx, vy = cxy, l1 - cxx
    if abs(vx) + abs(vy) < 1e-15:
        vx, vy = l1 - cyy, cxy
    norm = math.hypot(vx, vy)
    if norm < 1e-15:
        return (1.0, 0.0)
    return (vx / norm, vy / norm)


def _axes_aligned(a: tuple[float, float], b: tuple[float, float]) -> bool:
    return abs(a[0] * b[0] + a[1] * b[1]) >= math.cos(COLLINEAR_TURN_RAD)


def _is_axial_continuation(cloud: list[Vec3], ia: Sequence[int], ib: Sequence[int]) -> bool:
    """True when two pieces are collinear along one shaft, not a T/L/V crotch.

    The smaller fragment's centroid must lie along the larger piece's
    principal axis. When the fragment is large enough for a stable PCA,
    its axis must agree — that is what keeps a T-head (perpendicular)
    from merging onto a stem.
    """

    pa = [cloud[i] for i in ia]
    pb = [cloud[i] for i in ib]
    if len(pa) < 2 or len(pb) < 2:
        return False
    small, large = (pa, pb) if len(pa) <= len(pb) else (pb, pa)
    c_s = _centroid_xy(small)
    c_l = _centroid_xy(large)
    dx = c_s[0] - c_l[0]
    dy = c_s[1] - c_l[1]
    dist = math.hypot(dx, dy)
    if dist < VOXEL_LEAF_M * 0.5:
        return False
    axis = _principal_axis_xy(large)
    offset = (dx / dist, dy / dist)
    if not _axes_aligned(offset, axis):
        return False
    if len(small) < STUB_PCA_MIN_POINTS:
        return True
    return _axes_aligned(_principal_axis_xy(small), axis)


def _cut_owner_pair(
    cloud: list[Vec3],
    pieces: list[list[int]],
    cut: tuple[Vec2, Vec2],
) -> tuple[int, int] | None:
    thresh = VOXEL_LEAF_M * 1.5
    a, b = cut
    unique: list[int] = []
    for piece_i, piece in enumerate(pieces):
        for index in piece:
            point = cloud[index]
            if _dist_point_seg((point[0], point[1]), a, b) <= thresh:
                unique.append(piece_i)
                break
    if len(unique) != 2:
        return None
    return (unique[0], unique[1])


def _next_axial_merge_pair(
    cloud: list[Vec3],
    pieces: list[list[int]],
    cuts: list[tuple[Vec2, Vec2]],
) -> tuple[int, int, int] | None:
    best: tuple[int, float, int, int, int] | None = None
    for cut_i, cut in enumerate(cuts):
        pair = _cut_owner_pair(cloud, pieces, cut)
        if pair is None:
            continue
        i, j = pair
        if not _is_axial_continuation(cloud, pieces[i], pieces[j]):
            continue
        min_size = min(len(pieces[i]), len(pieces[j]))
        cut_len = math.hypot(cut[0][0] - cut[1][0], cut[0][1] - cut[1][1])
        cand = (min_size, cut_len, i, j, cut_i)
        if best is None or cand < best:
            best = cand
    if best is None:
        return None
    return (best[2], best[3], best[4])


def _merge_axial_pieces(
    cloud: list[Vec3],
    pieces: list[list[int]],
    cuts: list[tuple[Vec2, Vec2]],
) -> tuple[list[list[int]], list[tuple[Vec2, Vec2]]]:
    work = [list(piece) for piece in pieces]
    work_cuts = list(cuts)
    guard = len(work)
    while len(work) > 1 and guard > 0:
        guard -= 1
        pair = _next_axial_merge_pair(cloud, work, work_cuts)
        if pair is None:
            break
        i, j, cut_i = pair
        merged = work[i] + work[j]
        work = [piece for index, piece in enumerate(work) if index not in (i, j)]
        work.append(merged)
        if 0 <= cut_i < len(work_cuts):
            work_cuts = [cut for index, cut in enumerate(work_cuts) if index != cut_i]
    return (work, work_cuts)


def _xy_cell(point: Vec3) -> tuple[int, int]:
    return (math.floor(point[0] / VOXEL_LEAF_M), math.floor(point[1] / VOXEL_LEAF_M))


def _xy_cells(points: list[Vec3]) -> set[tuple[int, int]]:
    return {_xy_cell(point) for point in points}


def _segment_occupancy(points: list[Vec3]) -> set[tuple[int, int]]:
    return _fill_occupancy_holes(_xy_cells(points))


def _fill_occupancy_holes(occupied: set[tuple[int, int]]) -> set[tuple[int, int]]:
    if not occupied:
        return occupied
    xs = [c[0] for c in occupied]
    ys = [c[1] for c in occupied]
    x0, x1 = min(xs) - 1, max(xs) + 1
    y0, y1 = min(ys) - 1, max(ys) + 1
    outside: set[tuple[int, int]] = set()
    queue: deque[tuple[int, int]] = deque()
    for ix in range(x0, x1 + 1):
        for iy in (y0, y1):
            cell = (ix, iy)
            if cell not in occupied:
                outside.add(cell)
                queue.append(cell)
    for iy in range(y0, y1 + 1):
        for ix in (x0, x1):
            cell = (ix, iy)
            if cell not in occupied and cell not in outside:
                outside.add(cell)
                queue.append(cell)
    while queue:
        ix, iy = queue.popleft()
        for nx, ny in ((ix - 1, iy), (ix + 1, iy), (ix, iy - 1), (ix, iy + 1)):
            if nx < x0 or nx > x1 or ny < y0 or ny > y1:
                continue
            ncell = (nx, ny)
            if ncell in occupied or ncell in outside:
                continue
            outside.add(ncell)
            queue.append(ncell)
    filled = set(occupied)
    for ix in range(x0 + 1, x1):
        for iy in range(y0 + 1, y1):
            cell = (ix, iy)
            if cell not in outside:
                filled.add(cell)
    return filled


def _reachable_free(occupied: set[tuple[int, int]]) -> set[tuple[int, int]]:
    xs = [c[0] for c in occupied]
    ys = [c[1] for c in occupied]
    margin = 4
    x0, x1 = min(xs) - margin, max(xs) + margin
    y0, y1 = min(ys) - margin, max(ys) + margin
    seen: set[tuple[int, int]] = set()
    queue: deque[tuple[int, int]] = deque()
    for ix in range(x0, x1 + 1):
        for iy in (y0, y1):
            cell = (ix, iy)
            if cell not in occupied:
                seen.add(cell)
                queue.append(cell)
    for iy in range(y0, y1 + 1):
        for ix in (x0, x1):
            cell = (ix, iy)
            if cell not in occupied and cell not in seen:
                seen.add(cell)
                queue.append(cell)
    while queue:
        ix, iy = queue.popleft()
        for nx, ny in ((ix - 1, iy), (ix + 1, iy), (ix, iy - 1), (ix, iy + 1)):
            if nx < x0 or nx > x1 or ny < y0 or ny > y1:
                continue
            ncell = (nx, ny)
            if ncell in occupied or ncell in seen:
                continue
            seen.add(ncell)
            queue.append(ncell)
    return seen


def _convex_decompose_xy(
    cloud: list[Vec3], indices: list[int]
) -> tuple[list[list[int]], list[tuple[Vec2, Vec2]]]:
    points = [cloud[i] for i in indices]
    occupancy = _segment_occupancy(points)
    loops = _occupancy_loops(occupancy)
    if not loops:
        return ([], [])
    outer = max(loops, key=lambda loop: abs(_shoelace(loop)))
    outer = _simplify_collinear(outer)
    outer = _simplify_rdp(outer, VOXEL_LEAF_M)
    outer = _simplify_collinear(outer)
    outer = _drop_shallow_reflex(outer, SHALLOW_REFLEX_M)
    outer = _simplify_collinear(outer)
    if len(outer) < 3:
        return ([], [])
    if _shoelace(outer) < 0.0:
        outer = list(reversed(outer))
    hull = _convex_hull_2d(outer)
    hull_area = abs(_shoelace(hull)) if hull else 0.0
    poly_area = abs(_shoelace(outer))
    filled_hull = hull_area > 0.0 and poly_area / hull_area >= 0.85
    almost_convex = filled_hull and not _has_object_scale_reflex(outer)
    if _poly_convex(outer) or almost_convex:
        return ([list(indices)], [])
    triangles = _ear_clip(outer)
    if not triangles:
        return ([], [])
    groups, cuts = _hertel_mehlhorn(outer, triangles)
    pieces: list[list[int]] = []
    for group in groups:
        assigned = [
            indices[k]
            for k, point in enumerate(points)
            if _point_in_any_triangle((point[0], point[1]), outer, group)
        ]
        if assigned:
            pieces.append(assigned)
    return _merge_axial_pieces(cloud, pieces, cuts)


def _occupancy_loops(occupied: set[tuple[int, int]]) -> list[list[Vec2]]:
    adj: dict[tuple[int, int], list[tuple[int, int]]] = defaultdict(list)
    for ix, iy in occupied:
        if (ix, iy - 1) not in occupied:
            adj[(ix, iy)].append((ix + 1, iy))
        if (ix + 1, iy) not in occupied:
            adj[(ix + 1, iy)].append((ix + 1, iy + 1))
        if (ix, iy + 1) not in occupied:
            adj[(ix + 1, iy + 1)].append((ix, iy + 1))
        if (ix - 1, iy) not in occupied:
            adj[(ix, iy + 1)].append((ix, iy))
    used: set[tuple[tuple[int, int], tuple[int, int]]] = set()
    loops: list[list[Vec2]] = []
    starts = sorted(adj.keys(), key=lambda p: (p[1], p[0]))
    for start in starts:
        for dest in adj[start]:
            if (start, dest) in used:
                continue
            loop_g = _walk_boundary(adj, start, dest, used)
            if len(loop_g) >= 4:
                loops.append(
                    [(float(x) * VOXEL_LEAF_M, float(y) * VOXEL_LEAF_M) for x, y in loop_g]
                )
    return loops


def _walk_boundary(
    adj: dict[tuple[int, int], list[tuple[int, int]]],
    start: tuple[int, int],
    first: tuple[int, int],
    used: set[tuple[tuple[int, int], tuple[int, int]]],
) -> list[tuple[int, int]]:
    path = [start]
    prev, cur = start, first
    used.add((start, first))
    guard = 0
    while cur != start and guard < 10000:
        guard += 1
        path.append(cur)
        incoming = (cur[0] - prev[0], cur[1] - prev[1])
        nxt = _leftmost_turn(cur, incoming, adj.get(cur, []), prev)
        if nxt is None:
            break
        used.add((cur, nxt))
        prev, cur = cur, nxt
    if path and path[-1] == start:
        return path[:-1]
    return path


def _leftmost_turn(
    cur: tuple[int, int],
    incoming: tuple[int, int],
    options: list[tuple[int, int]],
    prev: tuple[int, int],
) -> tuple[int, int] | None:
    if not options:
        return None
    ix, iy = incoming
    ranked: list[tuple[float, tuple[int, int]]] = []
    for dest in options:
        if dest == prev and len(options) > 1:
            continue
        ox, oy = dest[0] - cur[0], dest[1] - cur[1]
        cross = ix * oy - iy * ox
        dot = ix * ox + iy * oy
        ranked.append((math.atan2(cross, dot), dest))
    if not ranked:
        return options[0]
    ranked.sort(key=lambda item: item[0], reverse=True)
    return ranked[0][1]


def _simplify_collinear(verts: list[Vec2]) -> list[Vec2]:
    if len(verts) < 4:
        return verts
    out: list[Vec2] = []
    n = len(verts)
    for i in range(n):
        prev = verts[(i - 1) % n]
        cur = verts[i]
        nxt = verts[(i + 1) % n]
        if abs(_cross2(_sub2(cur, prev), _sub2(nxt, cur))) > 1e-12:
            out.append(cur)
    return out if len(out) >= 3 else verts


def _simplify_rdp(verts: list[Vec2], eps: float) -> list[Vec2]:
    """Drop voxel-staircase jags on a chain; keep vertices farther than ``eps``."""

    if len(verts) < 4:
        return verts
    closed = list(verts) + [verts[0]]
    simplified = _rdp_open(closed, eps)
    if len(simplified) >= 2 and simplified[0] == simplified[-1]:
        simplified = simplified[:-1]
    return simplified if len(simplified) >= 3 else verts


def _drop_shallow_reflex(verts: list[Vec2], eps: float) -> list[Vec2]:
    """Drop occupancy-grid jags, not object-scale crotches.

    A voxel stair is a shallow reflex on a short edge, or a shallow jog
    whose adjacent edges are nearly collinear (bolt mid-shaft). A plier/T
    neck can be just as shallow in millimetres but both adjacent edges are
    long and turn; those stay. Global RDP is not used at this scale (it
    removes key stems).
    """

    if len(verts) < 4:
        return verts
    remaining = list(verts)
    for _ in range(len(verts)):
        n = len(remaining)
        if n < 4:
            return remaining
        ccw = _shoelace(remaining) > 0.0
        kept: list[Vec2] = []
        dropped = False
        for i in range(n):
            prev = remaining[(i - 1) % n]
            cur = remaining[i]
            nxt = remaining[(i + 1) % n]
            if _is_grid_jag(prev, cur, nxt, ccw, eps):
                dropped = True
                continue
            kept.append(cur)
        if len(kept) < 3:
            return remaining
        remaining = kept
        if not dropped:
            break
    return remaining


def _is_reflex(prev: Vec2, cur: Vec2, nxt: Vec2, ccw: bool) -> bool:
    cr = _cross2(_sub2(cur, prev), _sub2(nxt, cur))
    return cr < -1e-12 if ccw else cr > 1e-12


def _adjacent_edges(prev: Vec2, cur: Vec2, nxt: Vec2) -> tuple[float, float]:
    return (
        math.hypot(cur[0] - prev[0], cur[1] - prev[1]),
        math.hypot(nxt[0] - cur[0], nxt[1] - cur[1]),
    )


def _is_nearly_collinear(prev: Vec2, cur: Vec2, nxt: Vec2) -> bool:
    e1, e2 = _adjacent_edges(prev, cur, nxt)
    if e1 <= _EPS or e2 <= _EPS:
        return False
    cr = abs(_cross2(_sub2(cur, prev), _sub2(nxt, cur)))
    return cr / (e1 * e2) <= math.sin(COLLINEAR_TURN_RAD)


def _is_grid_jag(prev: Vec2, cur: Vec2, nxt: Vec2, ccw: bool, eps: float) -> bool:
    if not _is_reflex(prev, cur, nxt, ccw):
        return False
    if _dist_point_seg(cur, prev, nxt) > eps:
        return False
    e1, e2 = _adjacent_edges(prev, cur, nxt)
    return min(e1, e2) <= GRID_EDGE_M or _is_nearly_collinear(prev, cur, nxt)


def _has_object_scale_reflex(verts: list[Vec2]) -> bool:
    if len(verts) < 4:
        return False
    ccw = _shoelace(verts) > 0.0
    n = len(verts)
    for i in range(n):
        prev = verts[(i - 1) % n]
        cur = verts[i]
        nxt = verts[(i + 1) % n]
        if not _is_reflex(prev, cur, nxt, ccw):
            continue
        e1, e2 = _adjacent_edges(prev, cur, nxt)
        if min(e1, e2) > GRID_EDGE_M:
            return True
    return False


def _rdp_open(pts: list[Vec2], eps: float) -> list[Vec2]:
    if len(pts) < 3:
        return list(pts)
    start, end = pts[0], pts[-1]
    max_d = -1.0
    max_i = 0
    for i in range(1, len(pts) - 1):
        d = _dist_point_seg(pts[i], start, end)
        if d > max_d:
            max_d = d
            max_i = i
    if max_d <= eps:
        return [start, end]
    left = _rdp_open(pts[: max_i + 1], eps)
    right = _rdp_open(pts[max_i:], eps)
    return left[:-1] + right


def _shoelace(verts: list[Vec2]) -> float:
    total = 0.0
    n = len(verts)
    for i in range(n):
        x1, y1 = verts[i]
        x2, y2 = verts[(i + 1) % n]
        total += x1 * y2 - x2 * y1
    return 0.5 * total


def _poly_convex(verts: list[Vec2]) -> bool:
    n = len(verts)
    if n < 3:
        return False
    sign = 0.0
    for i in range(n):
        cr = _cross2(
            _sub2(verts[(i + 1) % n], verts[i]),
            _sub2(verts[(i + 2) % n], verts[(i + 1) % n]),
        )
        if abs(cr) < 1e-15:
            continue
        if sign == 0.0:
            sign = 1.0 if cr > 0.0 else -1.0
        elif cr * sign < 0.0:
            return False
    return True


def _convex_hull_2d(pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
    if len(pts) < 2:
        return list(pts)
    unique = sorted(set(pts))
    if len(unique) < 2:
        return unique

    def cross(
        origin: tuple[float, float],
        a: tuple[float, float],
        b: tuple[float, float],
    ) -> float:
        return (a[0] - origin[0]) * (b[1] - origin[1]) - (a[1] - origin[1]) * (b[0] - origin[0])

    lower: list[tuple[float, float]] = []
    for point in unique:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], point) <= 0.0:
            lower.pop()
        lower.append(point)
    upper: list[tuple[float, float]] = []
    for point in reversed(unique):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], point) <= 0.0:
            upper.pop()
        upper.append(point)
    return lower[:-1] + upper[:-1]


def _ear_clip(verts: list[Vec2]) -> list[tuple[int, int, int]]:
    n = len(verts)
    idx = list(range(n))
    triangles: list[tuple[int, int, int]] = []
    guard = n * n
    while len(idx) > 3 and guard > 0:
        guard -= 1
        clipped = False
        m = len(idx)
        for i in range(m):
            a, b, c = idx[(i - 1) % m], idx[i], idx[(i + 1) % m]
            if not _is_ear(verts, idx, a, b, c):
                continue
            triangles.append((a, b, c))
            del idx[i]
            clipped = True
            break
        if not clipped:
            break
    if len(idx) == 3:
        triangles.append((idx[0], idx[1], idx[2]))
    return triangles if len(triangles) >= 1 else []


def _is_ear(verts: list[Vec2], idx: list[int], a: int, b: int, c: int) -> bool:
    if _cross2(_sub2(verts[b], verts[a]), _sub2(verts[c], verts[b])) <= 1e-15:
        return False
    for i in idx:
        if i in (a, b, c):
            continue
        if _point_in_triangle(verts[i], verts[a], verts[b], verts[c]):
            return False
    return True


def _hertel_mehlhorn(
    verts: list[Vec2], triangles: list[tuple[int, int, int]]
) -> tuple[list[list[tuple[int, int, int]]], list[tuple[Vec2, Vec2]]]:
    parent = list(range(len(triangles)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[rj] = ri

    edge_to_tris: dict[tuple[int, int], list[int]] = defaultdict(list)
    for t_i, tri in enumerate(triangles):
        for u, v in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
            edge_to_tris[_edge_key(u, v)].append(t_i)

    internal = {edge: tris for edge, tris in edge_to_tris.items() if len(tris) == 2}
    merged_edges: set[tuple[int, int]] = set()
    changed = True
    while changed:
        changed = False
        for edge, (t0, t1) in list(internal.items()):
            if edge in merged_edges:
                continue
            if find(t0) == find(t1):
                continue
            if not _quad_convex(verts, triangles[t0], triangles[t1], edge):
                continue
            union(t0, t1)
            merged_edges.add(edge)
            changed = True

    groups_map: dict[int, list[tuple[int, int, int]]] = defaultdict(list)
    for t_i, tri in enumerate(triangles):
        groups_map[find(t_i)].append(tri)
    groups = list(groups_map.values())

    piece_of = {}
    for g_i, group in enumerate(groups):
        for tri in group:
            piece_of[tri] = g_i
    cuts: list[tuple[Vec2, Vec2]] = []
    for edge, (t0, t1) in internal.items():
        if edge in merged_edges:
            continue
        if piece_of[triangles[t0]] == piece_of[triangles[t1]]:
            continue
        u, v = edge
        cuts.append((verts[u], verts[v]))
    return groups, cuts


def _edge_key(u: int, v: int) -> tuple[int, int]:
    return (u, v) if u < v else (v, u)


def _quad_convex(
    verts: list[Vec2],
    tri_a: tuple[int, int, int],
    tri_b: tuple[int, int, int],
    edge: tuple[int, int],
) -> bool:
    a, b = edge
    ca = next(i for i in tri_a if i not in edge)
    cb = next(i for i in tri_b if i not in edge)
    quad = [verts[a], verts[ca], verts[b], verts[cb]]
    return _poly_convex(quad)


def _point_in_any_triangle(p: Vec2, verts: list[Vec2], group: list[tuple[int, int, int]]) -> bool:
    for a, b, c in group:
        if _point_in_triangle(p, verts[a], verts[b], verts[c]):
            return True
    return False


def _point_in_triangle(p: Vec2, a: Vec2, b: Vec2, c: Vec2) -> bool:
    v0 = _sub2(c, a)
    v1 = _sub2(b, a)
    v2 = _sub2(p, a)
    dot00 = _dot2(v0, v0)
    dot01 = _dot2(v0, v1)
    dot02 = _dot2(v0, v2)
    dot11 = _dot2(v1, v1)
    dot12 = _dot2(v1, v2)
    denom = dot00 * dot11 - dot01 * dot01
    if abs(denom) < 1e-18:
        return False
    u = (dot11 * dot02 - dot01 * dot12) / denom
    v = (dot00 * dot12 - dot01 * dot02) / denom
    return u >= -1e-9 and v >= -1e-9 and u + v <= 1.0 + 1e-9


def _contact_hits_cuts(hyp: GraspHypothesis, cuts: list[tuple[Vec2, Vec2]]) -> bool:
    if not cuts:
        return False
    close = _quat_rotate(hyp.xyzw, (1.0, 0.0, 0.0))
    half = hyp.width_m / 2.0
    left = (hyp.xyz[0] - close[0] * half, hyp.xyz[1] - close[1] * half)
    right = (hyp.xyz[0] + close[0] * half, hyp.xyz[1] + close[1] * half)
    thresh = VOXEL_LEAF_M
    return any(
        _dist_point_seg(left, a, b) <= thresh or _dist_point_seg(right, a, b) <= thresh
        for a, b in cuts
    )


def _fingers_in_free_space(
    hyp: GraspHypothesis,
    occupied: set[tuple[int, int]],
    reachable: set[tuple[int, int]],
) -> bool:
    close = _quat_rotate(hyp.xyzw, (1.0, 0.0, 0.0))
    offset = hyp.width_m / 2.0 + FINGER_THICKNESS_M / 2.0
    left = (
        hyp.xyz[0] - close[0] * offset,
        hyp.xyz[1] - close[1] * offset,
        hyp.xyz[2],
    )
    right = (
        hyp.xyz[0] + close[0] * offset,
        hyp.xyz[1] + close[1] * offset,
        hyp.xyz[2],
    )
    for tip in (left, right):
        cell = _xy_cell(tip)
        if cell in occupied or cell not in reachable:
            return False
    return True


def _quat_rotate(xyzw: tuple[float, float, float, float], vec: tuple[float, float, float]) -> Vec3:
    x, y, z, w = xyzw
    vx, vy, vz = vec
    tx = 2.0 * (y * vz - z * vy)
    ty = 2.0 * (z * vx - x * vz)
    tz = 2.0 * (x * vy - y * vx)
    return (
        vx + w * tx + (y * tz - z * ty),
        vy + w * ty + (z * tx - x * tz),
        vz + w * tz + (x * ty - y * tx),
    )


def _dist_point_seg(p: Vec2, a: Vec2, b: Vec2) -> float:
    ax, ay = a
    bx, by = b
    px, py = p
    dx, dy = bx - ax, by - ay
    len2 = dx * dx + dy * dy
    if len2 < 1e-18:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / len2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _sub2(a: Vec2, b: Vec2) -> Vec2:
    return (a[0] - b[0], a[1] - b[1])


def _dot2(a: Vec2, b: Vec2) -> float:
    return a[0] * b[0] + a[1] * b[1]


def _cross2(a: Vec2, b: Vec2) -> float:
    return a[0] * b[1] - a[1] * b[0]


def _handles_for_segment(
    cloud: list[Vec3],
    indices: list[int],
    whole_com: Vec3,
    object_span: float,
) -> list[GraspHypothesis]:
    segment = [cloud[i] for i in indices]
    centroid, axes = _pca(segment)
    if axes is None or centroid is None:
        return []
    normal, major, _minor = axes
    if abs(normal[2]) < TOPDOWN_MIN_ABS_NZ:
        return []
    if normal[2] > 0.0:
        normal = (-normal[0], -normal[1], -normal[2])
    major = _unit(_reject(major, normal))
    if major is None:
        return []
    # Right-handed columns f, a, -n with f × a = -n, so f = n × a.
    close = _unit(_cross(normal, major))
    if close is None:
        return []

    a_vals = [_dot(_sub(p, centroid), major) for p in segment]
    if not a_vals:
        return []
    a_min = min(a_vals)
    a_max = max(a_vals)
    centers: list[float] = [0.0]
    for step in (FINGER_THICKNESS_M, VOXEL_LEAF_M):
        a0 = a_min
        while a0 <= a_max + _EPS:
            centers.append(a0)
            a0 += step
    unique_centers: list[float] = []
    for value in centers:
        if not any(abs(value - kept) < VOXEL_LEAF_M * 0.25 for kept in unique_centers):
            unique_centers.append(value)

    raw_cells = _xy_cells(segment)
    occupancy = _fill_occupancy_holes(raw_cells)
    filled_cells = occupancy - raw_cells
    found: list[GraspHypothesis] = []
    seen: set[tuple[int, int, int]] = set()
    half_e = FINGER_THICKNESS_M / 2.0
    for a_center in unique_centers:
        handle = _evaluate_band(
            segment,
            cloud,
            centroid,
            close,
            major,
            normal,
            a_center,
            half_e,
            whole_com,
            object_span,
            occupancy,
            filled_cells,
        )
        if handle is None:
            continue
        key = (
            round(handle.xyz[0] * 1000.0),
            round(handle.xyz[1] * 1000.0),
            round(handle.xyz[2] * 1000.0),
        )
        if key in seen:
            continue
        seen.add(key)
        found.append(handle)
    return found


def _end_cluster(pairs: list[tuple[float, float]], low: bool) -> list[tuple[float, float]]:
    ranked = sorted(pairs, key=lambda item: item[0])
    extreme = ranked[0][0] if low else ranked[-1][0]
    window = max(VOXEL_LEAF_M, 0.5 * FINGER_THICKNESS_M)
    if low:
        cluster = [item for item in ranked if item[0] <= extreme + window]
    else:
        cluster = [item for item in ranked if item[0] >= extreme - window]
    if len(cluster) < 3:
        cluster = ranked[:3] if low else ranked[-3:]
    return cluster


def _contact_seed(cluster: list[tuple[float, float]], low: bool) -> tuple[float, float]:
    extreme_f = min(item[0] for item in cluster) if low else max(item[0] for item in cluster)
    at_extreme = [item for item in cluster if abs(item[0] - extreme_f) <= VOXEL_LEAF_M]
    seed = at_extreme or cluster
    n = float(len(seed))
    return (sum(item[0] for item in seed) / n, sum(item[1] for item in seed) / n)


def _contact_slope_angle(pairs: list[tuple[float, float]], low: bool) -> float:
    """Net silhouette tilt at one contact, in signed radians.

    Points inside ``CONTACT_RADIUS_M`` of the finger contact are binned along
    ``a``. Consecutive silhouette slopes ``df/da`` are summed with sign, then
    converted with ``atan(sum df / sum da)``. A symmetric vertex cancels; a
    one-sided ramp does not. A single-bin peak (pure vertex) is 0°. The sign
    is ``df/da`` along increasing ``a`` so two contacts can be compared.
    """

    cluster = _end_cluster(pairs, low)
    cf, ca = _contact_seed(cluster, low)
    radius2 = CONTACT_RADIUS_M * CONTACT_RADIUS_M
    local = [item for item in pairs if (item[0] - cf) ** 2 + (item[1] - ca) ** 2 <= radius2]
    if len(local) < 3:
        local = cluster
    bins: dict[int, list[float]] = defaultdict(list)
    inv = 1.0 / VOXEL_LEAF_M
    for f1, a1 in local:
        bins[round(a1 * inv)].append(f1)
    if len(bins) < 2:
        return 0.0
    silhouette: list[tuple[float, float]] = []
    for key in sorted(bins):
        samples = bins[key]
        f_edge = min(samples) if low else max(samples)
        silhouette.append((key * VOXEL_LEAF_M, f_edge))
    sum_df = 0.0
    sum_da = 0.0
    for index in range(1, len(silhouette)):
        da = silhouette[index][0] - silhouette[index - 1][0]
        if abs(da) < 1e-15:
            continue
        sum_df += silhouette[index][1] - silhouette[index - 1][1]
        sum_da += da
    if abs(sum_da) < 1e-15:
        return 0.0
    return math.atan(sum_df / sum_da)


def _silhouette_contact_angles(pairs: list[tuple[float, float]]) -> tuple[float, float]:
    """Left/right contact-patch net tilt vs ``f``, signed along ``+a``."""

    if len(pairs) < 8:
        return (math.pi / 2.0, math.pi / 2.0)
    return (_contact_slope_angle(pairs, True), _contact_slope_angle(pairs, False))


def _combined_contact_steepness(left: float, right: float) -> float:
    """Reject-cone metric: included opening when both faces taper opposite ways.

    Same-sign slopes are a sheared parallel pair; only ``max(|θL|, |θR|)``
    counts. Opposite signs with both faces above ``WEDGE_PAIR_MIN_RAD`` are a
    wedge, so the opening is ``|θL| + |θR|``. A ramp against a near-flat face
    does not get that sum.
    """

    mag_left = abs(left)
    mag_right = abs(right)
    if left * right < 0.0 and mag_left >= WEDGE_PAIR_MIN_RAD and mag_right >= WEDGE_PAIR_MIN_RAD:
        return mag_left + mag_right
    return max(mag_left, mag_right)


def _expected_band_cells(width_m: float) -> float:
    """XY cells in a finger-thick slice of opening ``width_m``."""

    return (max(width_m, VOXEL_LEAF_M) / VOXEL_LEAF_M) * (FINGER_THICKNESS_M / VOXEL_LEAF_M)


def _density_score(n_object_pts: int, fill_ratio: float, width_m: float) -> float:
    raw = min(1.0, n_object_pts / _expected_band_cells(width_m))
    ratio = max(0.0, min(1.0, fill_ratio))
    return raw * (1.0 - ratio) + FILLED_DENSITY * ratio


def _band_fill_ratio(
    occupied: set[tuple[int, int]],
    filled: set[tuple[int, int]],
    origin: Vec3,
    close: Vec3,
    major: Vec3,
    a_center: float,
    half_e: float,
    f_min: float,
    f_max: float,
) -> float:
    if not occupied or not filled:
        return 0.0
    n_occ = 0
    n_fill = 0
    for ix, iy in occupied:
        point = ((ix + 0.5) * VOXEL_LEAF_M, (iy + 0.5) * VOXEL_LEAF_M, origin[2])
        delta = _sub(point, origin)
        if abs(_dot(delta, major) - a_center) > half_e:
            continue
        f1 = _dot(delta, close)
        if f1 < f_min or f1 > f_max:
            continue
        n_occ += 1
        if (ix, iy) in filled:
            n_fill += 1
    if n_occ == 0:
        return 0.0
    return n_fill / float(n_occ)


def _evaluate_band(
    object_src: list[Vec3],
    obstacle_src: list[Vec3],
    origin: Vec3,
    close: Vec3,
    major: Vec3,
    normal: Vec3,
    a_center: float,
    half_e: float,
    mass_com: Vec3,
    mass_span: float,
    occupied: set[tuple[int, int]],
    filled: set[tuple[int, int]],
) -> GraspHypothesis | None:
    object_pts: list[Vec3] = []
    object_f: list[float] = []
    object_fa: list[tuple[float, float]] = []
    band_pts: list[tuple[Vec3, float]] = []
    for point in obstacle_src:
        delta = _sub(point, origin)
        f1 = _dot(delta, close)
        a1 = _dot(delta, major)
        if abs(a1 - a_center) > half_e:
            continue
        band_pts.append((point, f1))
    for point in object_src:
        delta = _sub(point, origin)
        f1 = _dot(delta, close)
        a1 = _dot(delta, major)
        n1 = _dot(delta, normal)
        if abs(a1 - a_center) > half_e:
            continue
        if -FINGER_LENGTH_M <= n1 <= VOXEL_LEAF_M:
            object_pts.append(point)
            object_f.append(f1)
            object_fa.append((f1, a1))
    if len(object_pts) < 8 or not object_f:
        return None
    f_min = min(object_f)
    f_max = max(object_f)
    width = f_max - f_min
    if width <= 0.0 or width > GRIPPER_MAX_APERTURE_M:
        return None
    for _, f1 in band_pts:
        if f_max < f1 <= f_max + CLEARANCE_GAP_M or f_min - CLEARANCE_GAP_M <= f1 < f_min:
            return None
    left_ang, right_ang = _silhouette_contact_angles(object_fa)
    steep = _combined_contact_steepness(left_ang, right_ang)
    if steep > MAX_CONTACT_ANGLE_RAD:
        return None

    mu = _centroid(object_pts)
    if mu is None:
        return None
    approach = (-normal[0], -normal[1], -normal[2])
    rotation = _orthonormal_pose(close, major, approach)
    if rotation is None:
        return None
    depth_bonus = 0.0
    for point in object_pts:
        if _dot(_sub(point, origin), normal) <= -MIN_GRASP_DEPTH_M:
            depth_bonus = DEPTH_BONUS
            break
    fill_ratio = _band_fill_ratio(
        occupied, filled, origin, close, major, a_center, half_e, f_min, f_max
    )
    density = _density_score(len(object_pts), fill_ratio, width)
    width_margin = 1.0 - width / GRIPPER_MAX_APERTURE_M
    align = 1.0 - steep / MAX_CONTACT_ANGLE_RAD
    com_prox = _com_proximity(mu, mass_com, mass_span)
    quality = (
        ALIGN_WEIGHT * align
        + DENSITY_WEIGHT * density
        + WIDTH_MARGIN_WEIGHT * width_margin
        + COM_PROX_WEIGHT * com_prox
        + depth_bonus
    )
    if quality <= 0.0:
        return None
    return GraspHypothesis(xyz=mu, xyzw=rotation, width_m=width, quality=quality)


def _orthonormal_pose(
    close: Vec3, major: Vec3, approach: Vec3
) -> tuple[float, float, float, float] | None:
    fx, fy, fz = close
    ax, ay, az = major
    zx, zy, zz = approach
    # Re-orthogonalize approach against f, a in case of drift.
    check = _cross(close, major)
    if _dot(check, approach) < 0.0:
        major = (-major[0], -major[1], -major[2])
        ax, ay, az = major
        check = _cross(close, major)
    check_u = _unit(check)
    if check_u is None:
        return None
    zx, zy, zz = check_u
    return _matrix_to_xyzw(fx, ax, zx, fy, ay, zy, fz, az, zz)


def _pca(points: list[Vec3]) -> tuple[Vec3 | None, tuple[Vec3, Vec3, Vec3] | None]:
    centroid = _centroid(points)
    if centroid is None or len(points) < 3:
        return None, None
    cov = _covariance(points, centroid)
    values, vectors = _eigh_sym3(cov)
    if values is None or vectors is None:
        return None, None
    # columns sorted by ascending eigenvalue: normal, minor, major
    normal = _unit((vectors[0][0], vectors[1][0], vectors[2][0]))
    minor = _unit((vectors[0][1], vectors[1][1], vectors[2][1]))
    major = _unit((vectors[0][2], vectors[1][2], vectors[2][2]))
    if normal is None or minor is None or major is None:
        return None, None
    return centroid, (normal, major, minor)


def _covariance(points: list[Vec3], centroid: Vec3) -> list[list[float]]:
    xx = xy = xz = yy = yz = zz = 0.0
    for point in points:
        dx = point[0] - centroid[0]
        dy = point[1] - centroid[1]
        dz = point[2] - centroid[2]
        xx += dx * dx
        xy += dx * dy
        xz += dx * dz
        yy += dy * dy
        yz += dy * dz
        zz += dz * dz
    n = float(len(points))
    return [
        [xx / n, xy / n, xz / n],
        [xy / n, yy / n, yz / n],
        [xz / n, yz / n, zz / n],
    ]


def _eigh_sym3(a: list[list[float]]) -> tuple[list[float] | None, list[list[float]] | None]:
    m = [row[:] for row in a]
    v = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
    for _ in range(32):
        p, q = 0, 1
        off = abs(m[0][1])
        for i, j in ((0, 2), (1, 2)):
            if abs(m[i][j]) > off:
                off = abs(m[i][j])
                p, q = i, j
        if off < 1e-15:
            break
        app = m[p][p]
        aqq = m[q][q]
        apq = m[p][q]
        theta = 0.5 * math.atan2(2.0 * apq, (aqq - app) if abs(aqq - app) > _EPS else _EPS)
        c = math.cos(theta)
        s = math.sin(theta)
        mpp = c * c * app - 2.0 * s * c * apq + s * s * aqq
        mqq = s * s * app + 2.0 * s * c * apq + c * c * aqq
        m[p][p] = mpp
        m[q][q] = mqq
        m[p][q] = 0.0
        m[q][p] = 0.0
        for k in range(3):
            if k in (p, q):
                continue
            mkp = m[k][p]
            mkq = m[k][q]
            m[k][p] = c * mkp - s * mkq
            m[p][k] = m[k][p]
            m[k][q] = s * mkp + c * mkq
            m[q][k] = m[k][q]
        for k in range(3):
            vkp = v[k][p]
            vkq = v[k][q]
            v[k][p] = c * vkp - s * vkq
            v[k][q] = s * vkp + c * vkq
    evals = [m[0][0], m[1][1], m[2][2]]
    order = sorted(range(3), key=lambda i: evals[i])
    values = [evals[i] for i in order]
    vectors = [[v[r][order[c]] for c in range(3)] for r in range(3)]
    return values, vectors


def _matrix_to_xyzw(
    r00: float,
    r01: float,
    r02: float,
    r10: float,
    r11: float,
    r12: float,
    r20: float,
    r21: float,
    r22: float,
) -> tuple[float, float, float, float]:
    trace = r00 + r11 + r22
    if trace > 0.0:
        s = 0.5 / math.sqrt(trace + 1.0)
        w = 0.25 / s
        x = (r21 - r12) * s
        y = (r02 - r20) * s
        z = (r10 - r01) * s
    elif r00 > r11 and r00 > r22:
        s = 2.0 * math.sqrt(max(0.0, 1.0 + r00 - r11 - r22))
        w = (r21 - r12) / s
        x = 0.25 * s
        y = (r01 + r10) / s
        z = (r02 + r20) / s
    elif r11 > r22:
        s = 2.0 * math.sqrt(max(0.0, 1.0 + r11 - r00 - r22))
        w = (r02 - r20) / s
        x = (r01 + r10) / s
        y = 0.25 * s
        z = (r12 + r21) / s
    else:
        s = 2.0 * math.sqrt(max(0.0, 1.0 + r22 - r00 - r11))
        w = (r10 - r01) / s
        x = (r02 + r20) / s
        y = (r12 + r21) / s
        z = 0.25 * s
    norm = math.sqrt(x * x + y * y + z * z + w * w)
    if norm < _EPS:
        return (0.0, 0.0, 0.0, 1.0)
    x, y, z, w = x / norm, y / norm, z / norm, w / norm
    if w < 0.0:
        return (-x, -y, -z, -w)
    return (x, y, z, w)


def _xy_radius(origin: Vec3, points: list[Vec3]) -> float:
    span = 0.0
    for point in points:
        dist = math.hypot(point[0] - origin[0], point[1] - origin[1])
        if dist > span:
            span = dist
    return max(span, VOXEL_LEAF_M)


def _com_proximity(mu: Vec3, mass_com: Vec3, mass_span: float) -> float:
    """1 at the whole-object XY centroid, 0 at its farthest in-plane point."""

    if mass_span <= 0.0:
        return 0.0
    dist = math.hypot(mu[0] - mass_com[0], mu[1] - mass_com[1])
    return max(0.0, 1.0 - dist / mass_span)


def _centroid(points: list[Vec3]) -> Vec3 | None:
    if not points:
        return None
    n = float(len(points))
    return (
        sum(p[0] for p in points) / n,
        sum(p[1] for p in points) / n,
        sum(p[2] for p in points) / n,
    )


def _dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a: Vec3, b: Vec3) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _dist2(a: Vec3, b: Vec3) -> float:
    dx = a[0] - b[0]
    dy = a[1] - b[1]
    dz = a[2] - b[2]
    return dx * dx + dy * dy + dz * dz


def _unit(v: Vec3) -> Vec3 | None:
    n = math.sqrt(_dot(v, v))
    if n < 1e-9:
        return None
    return (v[0] / n, v[1] / n, v[2] / n)


def _reject(v: Vec3, axis: Vec3) -> Vec3:
    proj = _dot(v, axis)
    return (v[0] - proj * axis[0], v[1] - proj * axis[1], v[2] - proj * axis[2])
