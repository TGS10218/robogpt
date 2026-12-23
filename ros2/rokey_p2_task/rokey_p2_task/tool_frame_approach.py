"""Stationary pick: approach along the grasp pose's tool Z.

Live path (`PickAndPlaceWorker._on_execute`): ``keep_grasp_orientation`` then
``derive_pick_pose``. Do not also flatten tool Z to world down.

Tool **+Z** is the TCP approach axis (into the object). PRE_GRASP is the
grasp pose offset along tool **−Z**. GRASP is the grasp pose. The 180° twin
stays in the worker after this module returns.

``derive_stage`` keeps that attitude. LIFT is ``stage_pose("lift")``:
**50 mm along base +Z** (``LIFT_BASE_Z_M``), not tool Z. DESCEND is
``stage_pose("grasp")`` / ``stage_pose("descend")`` with offset 0 — the
vision target Z, not a pad height. Grasp-only (`place_pose_mm` null)
stops after that pose. HOME is not issued here. Place stages stay
refused by ``stage_pose`` unless a place position is supplied.
Stationary objects only.
"""

from __future__ import annotations

import math

from rokey_p2_task.poses import stage_pose

Point3 = tuple[float, float, float]
Quaternion = tuple[float, float, float, float]

_UNIT_TOLERANCE = 0.05


def keep_grasp_orientation(orientation_xyzw: Quaternion) -> Quaternion | str:
    """Drop-in for ``vertical_world_approach``: same attitude, unit-quat gate only."""

    if not all(math.isfinite(value) for value in orientation_xyzw):
        return "grasp orientation carries a non-finite value"
    norm = math.sqrt(sum(value * value for value in orientation_xyzw))
    if abs(norm - 1.0) > _UNIT_TOLERANCE:
        return f"grasp orientation is not a unit quaternion (norm {norm:.4f})"
    x, y, z, w = (float(value) / norm for value in orientation_xyzw)
    return (x, y, z, w)


def derive_stage(
    stage: str,
    *,
    position_m: Point3,
    orientation_xyzw: Quaternion,
    offset_m: float,
    grasp_z_offset_m: float = 0.0,
    place_position_m: Point3 | None = None,
    place_above_m: float = 0.0,
) -> tuple[Point3, Quaternion] | str:
    """Stage pose in the grasp tool frame. Does not rewrite tool Z to world down.

    ``orientation_xyzw`` must already be ``keep_grasp_orientation`` (or an
    equivalent unit grasp attitude). Passing a world-flattened quaternion
    here would reproduce the test path.
    """

    oriented = keep_grasp_orientation(orientation_xyzw)
    if isinstance(oriented, str):
        return oriented
    return stage_pose(
        stage,
        position_m=position_m,
        orientation_xyzw=oriented,
        offset_m=offset_m,
        grasp_z_offset_m=grasp_z_offset_m,
        place_position_m=place_position_m,
        place_above_m=place_above_m,
    )
