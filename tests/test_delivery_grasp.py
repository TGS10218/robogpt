"""Unit tests for delivery grasp selection (Session 2 / Track B)."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "ros2" / "rokey_p2_task"
if str(PKG) not in sys.path:
    sys.path.insert(0, str(PKG))

from rokey_p2_task.delivery_grasp import (  # noqa: E402
    DeliveryGraspResult,
    GraspCandidateView,
    select_delivery_grasp,
)
from rokey_p2_task.poses import (  # noqa: E402
    rotate,
)


@dataclass
class MockCandidate:
    xyz: tuple[float, float, float]
    xyzw: tuple[float, float, float, float]
    quality: float


def test_select_delivery_grasp_empty() -> None:
    res = select_delivery_grasp([])
    assert isinstance(res, str)
    assert "no grasp candidates" in res


def test_select_delivery_grasp_single_candidate() -> None:
    cand = MockCandidate(xyz=(0.1, 0.0, 0.2), xyzw=(0.0, 0.0, 0.0, 1.0), quality=0.9)
    res = select_delivery_grasp([cand])
    assert isinstance(res, str)
    assert "prohibited zone" in res or "exclusion zone" in res


def test_select_delivery_grasp_all_in_prohibited_zone() -> None:
    c_human = MockCandidate(xyz=(0.10, 0.0, 0.20), xyzw=(0.0, 0.0, 0.0, 1.0), quality=0.95)
    # Distance is 0.02m (20mm), which is < 35mm
    c_close1 = MockCandidate(xyz=(0.12, 0.0, 0.20), xyzw=(0.0, 0.0, 0.0, 1.0), quality=0.85)
    # Distance is 0.025m (25mm), which is < 35mm
    c_close2 = MockCandidate(xyz=(0.10, 0.025, 0.20), xyzw=(0.0, 0.0, 0.0, 1.0), quality=0.80)

    res = select_delivery_grasp([c_human, c_close1, c_close2])
    assert isinstance(res, str)
    assert "prohibited zone" in res or "exclusion zone" in res


def test_select_delivery_grasp_selects_highest_outside_zone() -> None:
    c_human = MockCandidate(xyz=(0.10, 0.0, 0.20), xyzw=(0.0, 0.0, 0.0, 1.0), quality=0.95)
    # Inside exclusion zone (< 35mm), high quality
    c_inside = MockCandidate(xyz=(0.12, 0.0, 0.20), xyzw=(0.0, 0.0, 0.0, 1.0), quality=0.90)
    # Outside exclusion zone (50mm distance), best among valid
    c_robot_best = MockCandidate(xyz=(0.15, 0.0, 0.20), xyzw=(0.0, 0.0, 0.0, 1.0), quality=0.80)
    # Outside exclusion zone (100mm distance), lower quality
    c_robot_low = MockCandidate(xyz=(0.20, 0.0, 0.20), xyzw=(0.0, 0.0, 0.0, 1.0), quality=0.60)

    res = select_delivery_grasp([c_human, c_inside, c_robot_best, c_robot_low])
    assert isinstance(res, DeliveryGraspResult)
    assert res.human_candidate == c_human
    assert res.robot_candidate.quality == c_robot_best.quality
    assert res.distance_to_human_m == pytest.approx(0.05, abs=1e-5)
    assert res.human_position_m == (0.10, 0.0, 0.20)
    assert res.robot_position_m == (0.15, 0.0, 0.20)

    # Tuple unpacking test
    robot, human = res
    assert human == c_human
    assert robot.quality == c_robot_best.quality
    assert res[0] == robot
    assert res[1] == human


def test_select_delivery_grasp_aligns_tool_plus_y() -> None:
    # Human at (0.0, 0.10, 0.0)
    # Robot candidate at (0.0, 0.0, 0.0) -> relative vector vec_to_human = (0.0, +0.10, 0.0)
    #
    # Case A: Identity quaternion (0, 0, 0, 1).
    # Tool frame axes: X=(1,0,0), Y=(0,1,0), Z=(0,0,1).
    # Tool +Y is (0, 1, 0), so vec_to_human . tool_y = +0.10 > 0.
    # No 180° rotation needed.
    c_human = GraspCandidateView(xyz=(0.0, 0.10, 0.0), xyzw=(0.0, 0.0, 0.0, 1.0), quality=0.95)
    c_robot_a = GraspCandidateView(xyz=(0.0, 0.0, 0.0), xyzw=(0.0, 0.0, 0.0, 1.0), quality=0.80)

    res_a = select_delivery_grasp([c_human, c_robot_a])
    assert isinstance(res_a, DeliveryGraspResult)
    assert res_a.inverted_180 is False
    assert res_a.robot_orientation_xyzw == (0.0, 0.0, 0.0, 1.0)
    assert res_a.robot_candidate.xyzw == (0.0, 0.0, 0.0, 1.0)

    # Case B: Tool is rotated 180° around Z axis: q = (0, 0, 1, 0).
    # Then tool +Y is rotated to (0, -1, 0).
    # vec_to_human . tool_y = 0.10 * (-1) = -0.10 < 0.
    # Tool +Y points away from human, so 180° twin must be applied!
    # After twin: q' = q * (0, 0, 1, 0) = identity (0, 0, 0, 1), so tool +Y points back to (0, 1, 0).
    c_robot_b = GraspCandidateView(xyz=(0.0, 0.0, 0.0), xyzw=(0.0, 0.0, 1.0, 0.0), quality=0.80)

    res_b = select_delivery_grasp([c_human, c_robot_b])
    assert isinstance(res_b, DeliveryGraspResult)
    assert res_b.inverted_180 is True
    # Verify that the new orientation has tool +Y pointing towards human
    new_tool_y = rotate(res_b.robot_orientation_xyzw, (0.0, 1.0, 0.0))
    vec_to_human = (
        res_b.human_position_m[0] - res_b.robot_position_m[0],
        res_b.human_position_m[1] - res_b.robot_position_m[1],
        res_b.human_position_m[2] - res_b.robot_position_m[2],
    )
    dot = (
        vec_to_human[0] * new_tool_y[0]
        + vec_to_human[1] * new_tool_y[1]
        + vec_to_human[2] * new_tool_y[2]
    )
    assert dot > 0.0
    assert res_b.robot_candidate.xyzw == res_b.robot_orientation_xyzw


def test_select_delivery_grasp_duck_typing_pose() -> None:
    @dataclass
    class Pos:
        x: float
        y: float
        z: float

    @dataclass
    class Ori:
        x: float
        y: float
        z: float
        w: float

    @dataclass
    class Pose:
        position: Pos
        orientation: Ori

    @dataclass
    class CandidateWithPose:
        pose: Pose
        quality: float

    c_human = CandidateWithPose(
        pose=Pose(position=Pos(0.0, 0.1, 0.0), orientation=Ori(0.0, 0.0, 0.0, 1.0)),
        quality=0.9,
    )
    c_robot = CandidateWithPose(
        pose=Pose(position=Pos(0.0, 0.0, 0.0), orientation=Ori(0.0, 0.0, 0.0, 1.0)),
        quality=0.7,
    )

    res = select_delivery_grasp([c_human, c_robot])
    assert isinstance(res, DeliveryGraspResult)
    assert res.human_position_m == (0.0, 0.1, 0.0)
    assert res.robot_position_m == (0.0, 0.0, 0.0)
    assert res.distance_to_human_m == pytest.approx(0.1)
