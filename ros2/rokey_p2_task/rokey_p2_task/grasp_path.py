"""Stationary pick path: straight Cartesian segments, no spline.

Why this is not a blending / TOPP-RA planner
    ``PickAndPlaceUseCase`` waits for each ``MoveLine`` to finish because
    ADR 0005 W3 defines success as the arm **stopped** (joint_states).
    PRE_CLOSE overlaps APPROACH (fingers in flight). Between DESCEND and
    LIFT the gripper **grips** on a stopped arm. A curve through the via
    would skip GRIP. Overlap is not a blend radius.

    DSR ``amovel`` already tracks the shortest Cartesian line for one target.
    Vendor ``radius`` / ``blend_type`` exist on the controller ``MoveLine``
    but not on our ``MoveLine.srv``. This file does not add those fields.
    ``time=`` is not used: it makes Doosan ignore ``vel`` and ``acc``.

What it does
    Build the via list the worker already executes (PRE_GRASP → GRASP → LIFT)
    from ``stage_pose``, and refuse a blend radius for every pick pair that
    has a gripper step in between.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from rokey_p2_task.poses import PLACE_STAGES, Point3, Quaternion, stage_pose

_GRIPPER_BETWEEN: dict[tuple[str, str], str] = {
    ("pre_grasp", "grasp"): "PRE_CLOSE runs between APPROACH and DESCEND",
    ("grasp", "lift"): "GRIP runs between DESCEND and LIFT",
    ("place", "retract"): "RELEASE runs between PLACE and RETRACT",
}


@dataclass(frozen=True, slots=True)
class CartesianWaypoint:
    """One ``amovel`` target. ``settle`` is why the next step is not blended."""

    stage: str
    position_m: Point3
    orientation_xyzw: Quaternion
    settle: bool
    settle_reason: str


def shortest_cartesian(start_m: Point3, goal_m: Point3) -> tuple[Point3, Point3]:
    """The shortest path in R³ is the segment. ``amovel`` already follows it."""

    if not all(map(_finite, (*start_m, *goal_m))):
        raise ValueError("path ends must be finite")
    return start_m, goal_m


def blend_radius_m(previous_stage: str, next_stage: str) -> str:
    """Why this pair is not one blended curve. Always a refusal for pick stages."""

    between = _GRIPPER_BETWEEN.get((previous_stage, next_stage))
    if between is not None:
        return f"blend radius is 0: {between}; the arm must stop (ADR 0005 W3)"
    return (
        f"blend radius is 0: {previous_stage!r} → {next_stage!r} is still one "
        "MoveLine at a time; our MoveLine.srv has no radius field"
    )


def plan_stationary_pick(
    *,
    position_m: Point3,
    orientation_xyzw: Quaternion,
    offset_m: float,
    grasp_z_offset_m: float = 0.0,
    place_position_m: Point3 | None = None,
    place_above_m: float = 0.0,
) -> tuple[CartesianWaypoint, ...] | str:
    """PRE_GRASP, GRASP, LIFT via ``stage_pose``. LIFT is base +Z, not tool backup."""

    planned: list[CartesianWaypoint] = []
    for stage, reason in (
        ("pre_grasp", "PRE_CLOSE needs a stopped arm"),
        ("grasp", _GRIPPER_BETWEEN[("pre_grasp", "grasp")]),
        ("lift", _GRIPPER_BETWEEN[("grasp", "lift")]),
    ):
        derived = stage_pose(
            stage,
            position_m=position_m,
            orientation_xyzw=orientation_xyzw,
            offset_m=offset_m,
            grasp_z_offset_m=grasp_z_offset_m,
            place_position_m=place_position_m,
            place_above_m=place_above_m,
        )
        if isinstance(derived, str):
            return derived
        pose, attitude = derived
        planned.append(
            CartesianWaypoint(
                stage=stage,
                position_m=pose,
                orientation_xyzw=attitude,
                settle=True,
                settle_reason=reason,
            )
        )
    return tuple(planned)


def derive_pick_pose(
    stage: str,
    *,
    position_m: Point3,
    orientation_xyzw: Quaternion,
    offset_m: float,
    grasp_z_offset_m: float = 0.0,
    place_position_m: Point3 | None = None,
    place_above_m: float = 0.0,
) -> tuple[Point3, Quaternion] | str:
    """Worker entry: pick via from the plan, place/retract still ``stage_pose``."""

    if stage in PLACE_STAGES or stage == "retract":
        return stage_pose(
            stage,
            position_m=position_m,
            orientation_xyzw=orientation_xyzw,
            offset_m=offset_m,
            grasp_z_offset_m=grasp_z_offset_m,
            place_position_m=place_position_m,
            place_above_m=place_above_m,
        )
    lookup = "grasp" if stage == "descend" else stage
    planned = plan_stationary_pick(
        position_m=position_m,
        orientation_xyzw=orientation_xyzw,
        offset_m=offset_m,
        grasp_z_offset_m=grasp_z_offset_m,
        place_position_m=place_position_m,
        place_above_m=place_above_m,
    )
    if isinstance(planned, str):
        return planned
    for waypoint in planned:
        if waypoint.stage == lookup:
            return waypoint.position_m, waypoint.orientation_xyzw
    return f"unknown motion stage {stage!r}"


def _finite(value: float) -> bool:
    return math.isfinite(value)
