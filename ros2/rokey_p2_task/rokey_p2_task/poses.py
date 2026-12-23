"""Stage poses for pick-and-place. No rclpy.

Offset is along the tool Z of the grasp orientation, after the pose is in the
robot base frame. Backing off along +Z of the tool is `position - offset * z`.
Identity quaternion → Z=(0,0,1) → backup decreases z.

LIFT is not a backup. After GRIP it raises ``LIFT_BASE_Z_M`` along
``base_link`` +Z and keeps XY and the grasp attitude. APPROACH (PRE_GRASP)
and RETREAT share the same tool−Z backup — they must not mix that axis with
LIFT's world +Z. The live worker reaches this through ``derive_pick_pose``.
"""

from __future__ import annotations

import math

Point3 = tuple[float, float, float]
Quaternion = tuple[float, float, float, float]

_UNIT_TOLERANCE = 0.05
LIFT_BASE_Z_M = 0.050
"""After GRIP: raise this far along ``base_link`` +Z. Not ``pre_grasp_offset_m``."""
BACKUP_STAGES = frozenset({"pre_grasp", "retract"})
GRASP_STAGES = frozenset({"grasp", "descend"})
PLACE_STAGES = frozenset({"place_above", "place"})
# 180° about local Z, `(x, y, z, w)`. `q * this` flips both in-plane axes
# and keeps tool Z — the parallel-jaw twin (grasp contract §9-1).
_YAW_PI = (0.0, 0.0, 1.0, 0.0)


def rotate(quaternion: Quaternion, point: Point3) -> Point3:
    """`q * (0, p) * q^-1`. Order is `(x, y, z, w)` — the ROS order."""

    x, y, z, w = quaternion
    px, py, pz = point
    tx = 2.0 * (y * pz - z * py)
    ty = 2.0 * (z * px - x * pz)
    tz = 2.0 * (x * py - y * px)
    return (
        px + w * tx + (y * tz - z * ty),
        py + w * ty + (z * tx - x * tz),
        pz + w * tz + (x * ty - y * tx),
    )


def multiply(left: Quaternion, right: Quaternion) -> Quaternion:
    lx, ly, lz, lw = left
    rx, ry, rz, rw = right
    return (
        lw * rx + lx * rw + ly * rz - lz * ry,
        lw * ry - lx * rz + ly * rw + lz * rx,
        lw * rz + lx * ry - ly * rx + lz * rw,
        lw * rw - lx * rx - ly * ry - lz * rz,
    )


def tool_z(orientation_xyzw: Quaternion) -> Point3:
    return rotate(orientation_xyzw, (0.0, 0.0, 1.0))


def approach_retreat_position(
    position_m: Point3, orientation_xyzw: Quaternion, offset_m: float
) -> Point3:
    """PRE_GRASP and RETRACT: back off along tool −Z. Not ``base_link`` +Z."""

    return backed_off(position_m, orientation_xyzw, offset_m)


def _unit_or_reason(name: str, quaternion: Quaternion) -> Quaternion | str:
    if not all(math.isfinite(value) for value in quaternion):
        return f"{name} carries a non-finite value"
    norm = math.sqrt(sum(value * value for value in quaternion))
    if abs(norm - 1.0) > _UNIT_TOLERANCE:
        return f"{name} is not a unit quaternion (norm {norm:.4f})"
    return quaternion


def geodesic_rad(left: Quaternion, right: Quaternion) -> float:
    """Smallest rotation taking ``left`` onto ``right``. ``q`` and ``-q`` are one attitude."""

    dot = abs(sum(a * b for a, b in zip(left, right, strict=True)))
    return 2.0 * math.acos(min(dot, 1.0))


def parallel_gripper_yaw_twin(orientation_xyzw: Quaternion) -> Quaternion:
    """Rotate 180° about tool Z. Same grasp for a parallel jaw."""

    return multiply(orientation_xyzw, _YAW_PI)


def shortest_parallel_orientation(
    current_xyzw: Quaternion,
    target_xyzw: Quaternion,
) -> Quaternion | str:
    """Pick ``target`` or its tool-Z 180° twin, whichever is closer to ``current``.

    Grasp contract §9-1 (adopted 09-06): vision keeps one pose; the robot
    side evaluates both yaw ±180° solutions. This tree has no confirmed DH,
    so "evaluate" is geodesic distance on SO(3), not IK or joint limits.
    The shorter twin is at most 90° of tool-Z rotation from the longer one.
    T-SAFE R2–R4 saw a 176° J6 hop when the unsigned PCA axis went out as-is.

    Equal distance keeps the vision pose (``<``, not ``<=``). Cable-limit
    refusal is not here: that angle was not measured (T-SAFE §11 item 7).
    """

    current = _unit_or_reason("current tool orientation", current_xyzw)
    if isinstance(current, str):
        return current
    target = _unit_or_reason("target orientation", target_xyzw)
    if isinstance(target, str):
        return target
    twin = parallel_gripper_yaw_twin(target)
    if geodesic_rad(current, twin) < geodesic_rad(current, target):
        return twin
    return target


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
) -> Quaternion:
    """Rotation matrix (row-major) to ``(x, y, z, w)``. Same formula as vision."""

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
    if norm == 0.0:
        return (0.0, 0.0, 0.0, 1.0)
    x, y, z, w = x / norm, y / norm, z / norm, w / norm
    if w < 0.0:
        return (-x, -y, -z, -w)
    return (x, y, z, w)


def vertical_world_approach(orientation_xyzw: Quaternion) -> Quaternion | str:
    """Keep the in-plane close axis; force tool Z to world down.

    09-09 T-SAFE 4/4 used ``q = (cos(θ/2), sin(θ/2), 0, 0)`` — yaw only,
    tool Z = (0, 0, −1). Vision surface normals came in ~21° tilted, so the
    pad edge hit first. Backup along that tool Z raises world z
    (``position - offset * ẑ`` with ẑ_z = −1).
    """

    unit = _unit_or_reason("grasp orientation", orientation_xyzw)
    if isinstance(unit, str):
        return unit
    close = rotate(unit, (1.0, 0.0, 0.0))
    n = math.hypot(close[0], close[1])
    if n < 1e-6:
        return "grasp close axis is vertical; cannot flatten to a world-down approach"
    cx, cy = close[0] / n, close[1] / n
    # Columns are tool X, Y, Z in base. Y = Z × X with Z = (0,0,−1).
    return _matrix_to_xyzw(cx, cy, 0.0, cy, -cx, 0.0, 0.0, 0.0, -1.0)


def backed_off(position_m: Point3, orientation_xyzw: Quaternion, offset_m: float) -> Point3:
    axis = tool_z(orientation_xyzw)
    return (
        position_m[0] - offset_m * axis[0],
        position_m[1] - offset_m * axis[1],
        position_m[2] - offset_m * axis[2],
    )


def transform_pose(
    *,
    translation_m: Point3,
    rotation_xyzw: Quaternion,
    position_m: Point3,
    orientation_xyzw: Quaternion,
) -> tuple[Point3, Quaternion]:
    """Apply a parent<-child transform to a pose in the child frame."""

    rotated = rotate(rotation_xyzw, position_m)
    moved = (
        rotated[0] + translation_m[0],
        rotated[1] + translation_m[1],
        rotated[2] + translation_m[2],
    )
    return moved, multiply(rotation_xyzw, orientation_xyzw)


def place_apex_z_m(pick_z: float, box_top_z: float, place_above_m: float) -> float:
    """Via height that clears the box rim and the pick, along base +Z.

    ``Z_apex = max(Z_box_top + 0.050, Z_pick + 0.050)``. A configured
    ``place_above_m`` taller than 50 mm above the landing raises the box
    side; it cannot lower the 50 mm clearance. Written with ``if`` / ``else``
    rather than ``max()`` so the comparison stays a pair of limits, not a
    repair of the target.
    """

    box_clear = box_top_z + LIFT_BASE_Z_M
    extra = box_top_z + place_above_m
    if extra > box_clear:
        box_clear = extra
    pick_clear = pick_z + LIFT_BASE_Z_M
    if box_clear > pick_clear:
        return box_clear
    return pick_clear


def z_apex_m(z_box_top_m: float, z_pick_m: float) -> float:
    """Same number as ``place_apex_z_m`` with the 50 mm hover. QA lock name."""

    return place_apex_z_m(z_pick_m, z_box_top_m, LIFT_BASE_Z_M)


def stage_pose(
    stage: str,
    *,
    position_m: Point3,
    orientation_xyzw: Quaternion,
    offset_m: float,
    grasp_z_offset_m: float = 0.0,
    place_position_m: Point3 | None = None,
    place_above_m: float = 0.0,
) -> tuple[Point3, Quaternion] | str:
    """Base-frame grasp pose in, stage pose out, or a refusal string.

    PLACE stages go to ``place_position_m`` (base metres) with the grasp
    attitude kept. ``place_above`` is the via at ``place_apex_z_m`` over the
    box XY so the last stretch is a vertical descent. ``lift`` uses that same
    apex when a place pose is supplied, so pick → via → box-top is three
    straight segments that clear the rim. Without a place position PLACE
    stages are refused — inventing a destination here would be the 09-08
    failure mode.
    """

    if not math.isfinite(offset_m) or offset_m <= 0.0:
        return "pre_grasp_offset_m must be a positive finite number"
    if not math.isfinite(grasp_z_offset_m) or grasp_z_offset_m < 0.0:
        return "grasp_z_offset_m must be a non-negative finite number"
    norm = math.sqrt(sum(value * value for value in orientation_xyzw))
    if abs(norm - 1.0) > _UNIT_TOLERANCE:
        return f"orientation is not a unit quaternion (norm {norm:.4f})"
    if stage in BACKUP_STAGES:
        return approach_retreat_position(position_m, orientation_xyzw, offset_m), orientation_xyzw
    if stage == "lift":
        # World +Z, same XY. Tool−Z backup here retraces PRE_GRASP and, on a
        # tilted grasp, drags the pads across the table. With a place pose the
        # lift is the first leg of the via-point arc: up to Z_apex at pick XY.
        lift_z = position_m[2] + LIFT_BASE_Z_M
        if place_position_m is not None:
            if len(place_position_m) != 3 or not all(math.isfinite(v) for v in place_position_m):
                return "place position must be three finite numbers"
            if not math.isfinite(place_above_m) or place_above_m <= 0.0:
                return "place_above_mm must be a positive finite number"
            lift_z = place_apex_z_m(position_m[2], place_position_m[2], place_above_m)
        lifted = (
            position_m[0],
            position_m[1],
            lift_z,
        )
        return lifted, orientation_xyzw
    if stage in GRASP_STAGES:
        # Offset 0 is the vision point (identity). A positive value backs
        # off along tool −Z; it is not a pad-down or object-center drop.
        # DESCEND (`descend` / `grasp`) with offset 0 keeps the candidate Z.
        return backed_off(position_m, orientation_xyzw, grasp_z_offset_m), orientation_xyzw
    if stage in PLACE_STAGES:
        if place_position_m is None:
            return "place is not configured (grasp-only)"
        if len(place_position_m) != 3 or not all(math.isfinite(v) for v in place_position_m):
            return "place position must be three finite numbers"
        if not math.isfinite(place_above_m) or place_above_m <= 0.0:
            return "place_above_mm must be a positive finite number"
        if stage == "place_above":
            apex = place_apex_z_m(position_m[2], place_position_m[2], place_above_m)
            return (
                place_position_m[0],
                place_position_m[1],
                apex,
            ), orientation_xyzw
        return (place_position_m[0], place_position_m[1], place_position_m[2]), orientation_xyzw
    return f"unknown motion stage {stage!r}"
