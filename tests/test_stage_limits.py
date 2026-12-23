"""Stage envelopes stay under the operator ceiling and inside the MoveLine band."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TASK_PKG = ROOT / "ros2" / "rokey_p2_task"
ROBOT_PKG = ROOT / "ros2" / "rokey_p2_robot"
for path in (TASK_PKG, ROBOT_PKG):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from rokey_p2_robot.dispatch import SPEED_RATIO_MAX, SPEED_RATIO_MIN  # noqa: E402
from rokey_p2_task.stage_limits import SPEED_RATIO_MAX as TASK_MAX  # noqa: E402
from rokey_p2_task.stage_limits import SPEED_RATIO_MIN as TASK_MIN  # noqa: E402
from rokey_p2_task.stage_limits import ratios_for_stage  # noqa: E402


def test_the_band_matches_the_move_line_contract() -> None:
    assert TASK_MIN == SPEED_RATIO_MIN == 0.05
    assert TASK_MAX == SPEED_RATIO_MAX == 0.5


def test_transit_keeps_the_requested_ceiling() -> None:
    for stage in ("pre_grasp", "retract"):
        assert ratios_for_stage(stage, speed_ratio=0.2, accel_ratio=0.2) == (0.2, 0.2)


def test_grasp_and_lift_cut_speed_and_accel() -> None:
    grasp_speed, grasp_accel = ratios_for_stage("grasp", speed_ratio=0.2, accel_ratio=0.2)
    lift_speed, lift_accel = ratios_for_stage("lift", speed_ratio=0.2, accel_ratio=0.2)
    assert (grasp_speed, grasp_accel) == pytest.approx((0.08, 0.06))
    assert (lift_speed, lift_accel) == pytest.approx((0.11, 0.08))
    assert grasp_speed < 0.2
    assert grasp_accel < lift_accel < 0.2


def test_a_scaled_value_never_exceeds_the_request() -> None:
    speed, accel = ratios_for_stage("grasp", speed_ratio=0.5, accel_ratio=0.5)
    assert speed <= 0.5
    assert accel <= 0.5
    assert SPEED_RATIO_MIN <= speed <= SPEED_RATIO_MAX
    assert SPEED_RATIO_MIN <= accel <= SPEED_RATIO_MAX


def test_the_floor_is_the_move_line_minimum_not_a_zero() -> None:
    # 0.05 × 0.40 = 0.02, which the node would refuse. The envelope must not
    # turn a legal request into an illegal one.
    speed, accel = ratios_for_stage("grasp", speed_ratio=0.05, accel_ratio=0.05)
    assert speed == SPEED_RATIO_MIN
    assert accel == SPEED_RATIO_MIN


def test_an_unknown_stage_is_not_invented_faster() -> None:
    assert ratios_for_stage("not_a_stage", speed_ratio=0.2, accel_ratio=0.2) == (0.2, 0.2)


def test_place_sets_down_under_the_contact_law_and_place_above_transits() -> None:
    assert ratios_for_stage("place", speed_ratio=0.2, accel_ratio=0.2) == pytest.approx(
        (0.08, 0.06)
    )
    assert ratios_for_stage("place_above", speed_ratio=0.2, accel_ratio=0.2) == (0.2, 0.2)
