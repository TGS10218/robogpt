"""Wrist singularity gate — Yoshikawa w ∝ |sin(θ5)|, judged from current J5."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ROBOT_PKG = ROOT / "ros2" / "rokey_p2_robot"
if str(ROBOT_PKG) not in sys.path:
    sys.path.insert(0, str(ROBOT_PKG))

from rokey_p2_robot.wrist import (  # noqa: E402
    WRIST_DAMP_DEG,
    WRIST_REFUSE_DEG,
    joint_sample_problem,
    ordered_arm_joints,
    wrist_singularity_problem,
    wrist_speed_scale,
)

HOME = (0.0, 0.0, math.pi / 2, 0.0, math.pi / 2, 0.0)
"""M9-d arrival [0, 0, 90, 0, 90, 0] °, in radians."""
ALL_ZERO = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
JOINT_NAMES = tuple(f"joint_{index}" for index in range(1, 7))


def _at_j5(deg: float) -> tuple[float, ...]:
    return (0.0, 0.0, math.pi / 2, 0.0, math.radians(deg), 0.0)


def test_joint_positions_are_ordered_by_name_not_array_index() -> None:
    names = ("joint_6", "joint_5", "joint_4", "joint_3", "joint_2", "joint_1")
    positions = (6.0, 5.0, 4.0, 3.0, 2.0, 1.0)
    assert ordered_arm_joints(names, positions) == (1.0, 2.0, 3.0, 4.0, 5.0, 6.0)


def test_extra_named_joints_do_not_shift_j5() -> None:
    names = ("finger_joint", *JOINT_NAMES)
    positions = (99.0, *HOME)
    assert ordered_arm_joints(names, positions) == HOME


def test_missing_or_duplicate_joint_names_are_refused() -> None:
    missing = ordered_arm_joints(JOINT_NAMES[:-1], HOME[:-1])
    duplicate = ordered_arm_joints(
        ("joint_1", "joint_2", "joint_3", "joint_4", "joint_5", "joint_5"),
        HOME,
    )
    assert isinstance(missing, str)
    assert "joint_6" in missing
    assert isinstance(duplicate, str)
    assert "duplicate" in duplicate


def test_name_position_length_mismatch_is_refused() -> None:
    problem = ordered_arm_joints(JOINT_NAMES, HOME[:-1])
    assert isinstance(problem, str)
    assert "lengths differ" in problem


def test_missing_joints_are_not_a_singularity() -> None:
    # Freshness is `joint_sample_problem`. Missing joints here are "not yet
    # judged", not a wrist singularity. Speed scale must not treat that as 1.0.
    assert wrist_singularity_problem(None) is None
    with pytest.raises(ValueError, match="missing"):
        wrist_speed_scale(None)


def test_missing_joint_sample_is_a_freshness_refusal() -> None:
    problem = joint_sample_problem(None, now=10.0, max_age_s=0.04)
    assert problem is not None
    assert "has not been observed" in problem


def test_old_joint_sample_is_refused_before_a_move() -> None:
    sample = (HOME, 9.0)
    problem = joint_sample_problem(sample, now=10.0, max_age_s=0.04)
    assert problem is not None
    assert "stale" in problem


def test_fresh_joint_sample_can_reach_the_singularity_gate() -> None:
    sample = (HOME, 9.98)
    assert joint_sample_problem(sample, now=10.0, max_age_s=0.04) is None


def test_future_monotonic_stamp_is_refused() -> None:
    sample = (HOME, 10.01)
    problem = joint_sample_problem(sample, now=10.0, max_age_s=0.04)
    assert problem is not None
    assert "future" in problem


def test_the_all_zero_pose_is_refused() -> None:
    # M9-d: virtual-robot start, task-space jog rejected. J5 = 0.
    problem = wrist_singularity_problem(ALL_ZERO)
    assert problem is not None
    assert "wrist singularity" in problem
    assert "J5=0.00" in problem


def test_home_is_not_a_wrist_singularity() -> None:
    assert wrist_singularity_problem(HOME) is None
    assert wrist_speed_scale(HOME) == 1.0


def test_j5_at_180_is_the_other_wrist_singularity() -> None:
    problem = wrist_singularity_problem(_at_j5(180.0))
    assert problem is not None
    assert "wrist singularity" in problem


def test_two_degrees_is_the_refuse_floor() -> None:
    just_inside = wrist_singularity_problem(_at_j5(WRIST_REFUSE_DEG - 0.1))
    just_outside = wrist_singularity_problem(_at_j5(WRIST_REFUSE_DEG + 0.1))
    assert just_inside is not None
    assert just_outside is None


def test_dls_scale_is_one_outside_the_damp_cone_and_less_inside() -> None:
    assert wrist_speed_scale(_at_j5(90.0)) == 1.0
    assert wrist_speed_scale(_at_j5(WRIST_DAMP_DEG)) == pytest.approx(1.0)
    scaled = wrist_speed_scale(_at_j5(5.0))
    expected = abs(math.sin(math.radians(5.0))) / math.sin(math.radians(WRIST_DAMP_DEG))
    assert scaled == pytest.approx(expected)
    assert 0.0 < scaled < 1.0


def test_too_few_joints_is_a_refusal_not_a_guess() -> None:
    problem = wrist_singularity_problem((0.0, 0.0, 0.0))
    assert problem is not None
    assert "index 4" in problem
    with pytest.raises(ValueError, match="index 4"):
        wrist_speed_scale((0.0, 0.0, 0.0))
