"""Delivery grasp selection: human exclusion zone and +Y handover alignment.

Scenario requirements:
1. The candidate with the highest score is assumed to be where the human will grasp.
2. The area around that human grasp is treated as a prohibited (exclusion) zone.
3. Among candidates outside the prohibited zone, select the highest-scoring candidate for the robot.
4. Orient the robot grasp pose so that the assumed human grasp point lies towards
   the tool coordinate system's +Y axis (leveraging 180° parallel-gripper symmetry).
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from rokey_p2_task.poses import (
    Point3,
    Quaternion,
    parallel_gripper_yaw_twin,
    rotate,
)

DEFAULT_PROHIBITED_RADIUS_M = 0.035


@dataclass(frozen=True, slots=True)
class GraspCandidateView:
    """Lightweight representation of a grasp candidate."""

    xyz: tuple[float, float, float]
    xyzw: tuple[float, float, float, float]
    quality: float
    width_m: float = 0.0


@dataclass(frozen=True, slots=True)
class DeliveryGraspResult:
    """Outcome of delivery grasp selection.

    Provides attribute access for detailed inspection and iterable unpacking
    `(robot_candidate, human_candidate) = result` for tuple compatibility.
    """

    robot_candidate: Any
    human_candidate: Any
    robot_position_m: Point3
    robot_orientation_xyzw: Quaternion
    human_position_m: Point3
    distance_to_human_m: float
    inverted_180: bool

    def __iter__(self):
        return iter((self.robot_candidate, self.human_candidate))

    def __getitem__(self, index: int) -> Any:
        return (self.robot_candidate, self.human_candidate)[index]


def _get_position(candidate: Any) -> Point3:
    if hasattr(candidate, "xyz"):
        val = candidate.xyz
        return (float(val[0]), float(val[1]), float(val[2]))
    if hasattr(candidate, "position"):
        pos = candidate.position
        if hasattr(pos, "x"):
            return (float(pos.x), float(pos.y), float(pos.z))
        return (float(pos[0]), float(pos[1]), float(pos[2]))
    if hasattr(candidate, "pose"):
        pos = candidate.pose.position
        return (float(pos.x), float(pos.y), float(pos.z))
    raise ValueError("candidate has neither xyz, position, nor pose.position")


def _get_quaternion(candidate: Any) -> Quaternion:
    if hasattr(candidate, "xyzw"):
        val = candidate.xyzw
        return (float(val[0]), float(val[1]), float(val[2]), float(val[3]))
    if hasattr(candidate, "orientation"):
        ori = candidate.orientation
        if hasattr(ori, "x"):
            return (float(ori.x), float(ori.y), float(ori.z), float(ori.w))
        return (float(ori[0]), float(ori[1]), float(ori[2]), float(ori[3]))
    if hasattr(candidate, "pose"):
        ori = candidate.pose.orientation
        return (float(ori.x), float(ori.y), float(ori.z), float(ori.w))
    raise ValueError("candidate has neither xyzw, orientation, nor pose.orientation")


def _get_quality(candidate: Any) -> float:
    if hasattr(candidate, "quality"):
        return float(candidate.quality)
    raise ValueError("candidate has no quality attribute")


def _distance_m(p1: Point3, p2: Point3) -> float:
    return math.sqrt((p1[0] - p2[0]) ** 2 + (p1[1] - p2[1]) ** 2 + (p1[2] - p2[2]) ** 2)


def select_delivery_grasp(
    candidates: Sequence[Any],
    *,
    prohibited_radius_m: float = DEFAULT_PROHIBITED_RADIUS_M,
) -> DeliveryGraspResult | str:
    """Select the robot grasp candidate and orient tool +Y towards the human grasp point.

    Parameters
    ----------
    candidates:
        Sequence of grasp candidate objects. Each candidate must provide position,
        quaternion orientation, and quality score.
    prohibited_radius_m:
        Radius around the top-scoring human grasp candidate within which robot grasp
        is prohibited (default: 35mm).

    Returns
    -------
    DeliveryGraspResult or an error string if no valid candidate can be selected.
    """
    if not candidates:
        return "no grasp candidates provided"

    # Step A: Human grasp hypothesis is the candidate with highest quality
    sorted_candidates = sorted(candidates, key=_get_quality, reverse=True)
    human_candidate = sorted_candidates[0]
    human_pos = _get_position(human_candidate)

    # Step B: Filter out candidates inside the prohibited exclusion zone
    valid_robot_candidates: list[tuple[Any, Point3, Quaternion, float]] = []
    for cand in sorted_candidates[1:]:
        c_pos = _get_position(cand)
        dist = _distance_m(c_pos, human_pos)
        if dist >= prohibited_radius_m:
            c_quat = _get_quaternion(cand)
            valid_robot_candidates.append((cand, c_pos, c_quat, dist))

    if not valid_robot_candidates:
        num_excluded = len(sorted_candidates) - 1
        return (
            f"all {num_excluded} secondary candidate(s) fall within the human grasp exclusion zone "
            f"(prohibited zone radius: {prohibited_radius_m * 1000:.1f} mm)"
        )

    # Highest quality among the valid candidates outside prohibited zone
    robot_cand_orig, robot_pos, robot_quat, dist_to_human = valid_robot_candidates[0]

    # Step C: Align tool +Y axis towards human grasp position
    vec_to_human = (
        human_pos[0] - robot_pos[0],
        human_pos[1] - robot_pos[1],
        human_pos[2] - robot_pos[2],
    )
    tool_y_in_base = rotate(robot_quat, (0.0, 1.0, 0.0))
    dot = (
        vec_to_human[0] * tool_y_in_base[0]
        + vec_to_human[1] * tool_y_in_base[1]
        + vec_to_human[2] * tool_y_in_base[2]
    )

    if dot < 0.0:
        final_quat = parallel_gripper_yaw_twin(robot_quat)
        inverted = True
    else:
        final_quat = robot_quat
        inverted = False

    # Create updated robot candidate if orientation changed
    if inverted:
        if dataclasses.is_dataclass(robot_cand_orig):
            if hasattr(robot_cand_orig, "xyzw"):
                robot_candidate = dataclasses.replace(robot_cand_orig, xyzw=final_quat)
            elif hasattr(robot_cand_orig, "orientation"):
                robot_candidate = dataclasses.replace(robot_cand_orig, orientation=final_quat)
            else:
                robot_candidate = robot_cand_orig
        elif hasattr(robot_cand_orig, "xyzw"):
            try:
                robot_cand_orig.xyzw = final_quat
            except Exception:
                pass
            robot_candidate = robot_cand_orig
        else:
            robot_candidate = robot_cand_orig
    else:
        robot_candidate = robot_cand_orig

    return DeliveryGraspResult(
        robot_candidate=robot_candidate,
        human_candidate=human_candidate,
        robot_position_m=robot_pos,
        robot_orientation_xyzw=final_quat,
        human_position_m=human_pos,
        distance_to_human_m=dist_to_human,
        inverted_180=inverted,
    )
