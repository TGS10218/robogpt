"""Straight pick via list. Not a spline; blend across gripper stages is refused."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "ros2" / "rokey_p2_task"
if str(PKG) not in sys.path:
    sys.path.insert(0, str(PKG))

from rokey_p2_task.grasp_path import (  # noqa: E402
    blend_radius_m,
    derive_pick_pose,
    plan_stationary_pick,
    shortest_cartesian,
)
from rokey_p2_task.poses import backed_off, place_apex_z_m, stage_pose  # noqa: E402

IDENTITY = (0.0, 0.0, 0.0, 1.0)
GRASP = (0.2, -0.05, 0.40)
OFFSET = 0.10


def test_shortest_cartesian_is_the_segment() -> None:
    start, goal = (0.0, 0.0, 0.0), (0.3, 0.0, 0.0)
    assert shortest_cartesian(start, goal) == (start, goal)


def test_shortest_cartesian_refuses_nan() -> None:
    with pytest.raises(ValueError, match="finite"):
        shortest_cartesian((0.0, 0.0, 0.0), (float("nan"), 0.0, 0.0))


def test_blend_across_preclose_is_refused() -> None:
    reason = blend_radius_m("pre_grasp", "grasp")
    assert "PRE_CLOSE" in reason
    assert "W3" in reason
    assert "0" in reason


def test_blend_across_grip_is_refused() -> None:
    reason = blend_radius_m("grasp", "lift")
    assert "GRIP" in reason


def test_plan_matches_stage_pose_and_always_settles() -> None:
    planned = plan_stationary_pick(position_m=GRASP, orientation_xyzw=IDENTITY, offset_m=OFFSET)
    assert not isinstance(planned, str)
    assert [item.stage for item in planned] == ["pre_grasp", "grasp", "lift"]
    assert all(item.settle for item in planned)
    pre = stage_pose("pre_grasp", position_m=GRASP, orientation_xyzw=IDENTITY, offset_m=OFFSET)
    at = stage_pose("grasp", position_m=GRASP, orientation_xyzw=IDENTITY, offset_m=OFFSET)
    lift = stage_pose("lift", position_m=GRASP, orientation_xyzw=IDENTITY, offset_m=OFFSET)
    assert not isinstance(pre, str) and not isinstance(at, str) and not isinstance(lift, str)
    assert planned[0].position_m == pytest.approx(pre[0])
    assert planned[1].position_m == pytest.approx(at[0])
    assert planned[2].position_m == pytest.approx(lift[0])
    assert planned[0].position_m == pytest.approx(backed_off(GRASP, IDENTITY, OFFSET))
    assert planned[2].position_m != pytest.approx(planned[0].position_m)


def test_live_lift_matches_derive_stage_not_tool_backup() -> None:
    from math import cos, radians, sin

    from rokey_p2_task.tool_frame_approach import derive_stage

    tilt = (0.0, sin(radians(21.0) / 2.0), 0.0, cos(radians(21.0) / 2.0))
    live = derive_pick_pose("lift", position_m=GRASP, orientation_xyzw=tilt, offset_m=OFFSET)
    designed = derive_stage("lift", position_m=GRASP, orientation_xyzw=tilt, offset_m=OFFSET)
    backup = stage_pose("pre_grasp", position_m=GRASP, orientation_xyzw=tilt, offset_m=OFFSET)
    assert not isinstance(live, str) and not isinstance(designed, str)
    assert not isinstance(backup, str)
    assert live[0] == pytest.approx(designed[0])
    assert live[0] == pytest.approx((GRASP[0], GRASP[1], GRASP[2] + 0.050))
    assert live[0] != pytest.approx(backup[0])


def test_pre_grasp_to_grasp_is_the_shortest_line_along_tool_z() -> None:
    planned = plan_stationary_pick(position_m=GRASP, orientation_xyzw=IDENTITY, offset_m=OFFSET)
    assert not isinstance(planned, str)
    start, goal = shortest_cartesian(planned[0].position_m, planned[1].position_m)
    delta = tuple(goal[i] - start[i] for i in range(3))
    assert delta == pytest.approx((0.0, 0.0, OFFSET))


def test_derive_pick_pose_matches_the_plan() -> None:
    derived = derive_pick_pose(
        "pre_grasp", position_m=GRASP, orientation_xyzw=IDENTITY, offset_m=OFFSET
    )
    planned = plan_stationary_pick(position_m=GRASP, orientation_xyzw=IDENTITY, offset_m=OFFSET)
    assert not isinstance(derived, str) and not isinstance(planned, str)
    assert derived[0] == pytest.approx(planned[0].position_m)


def test_place_still_refused() -> None:
    refusal = derive_pick_pose(
        "place", position_m=GRASP, orientation_xyzw=IDENTITY, offset_m=OFFSET
    )
    assert refusal == "place is not configured (grasp-only)"


def test_lift_with_place_uses_the_apex_not_fifty_mm() -> None:
    plate = (0.3306, 0.0735, 0.0726)
    planned = plan_stationary_pick(
        position_m=GRASP,
        orientation_xyzw=IDENTITY,
        offset_m=OFFSET,
        place_position_m=plate,
        place_above_m=0.030,
    )
    lift = derive_pick_pose(
        "lift",
        position_m=GRASP,
        orientation_xyzw=IDENTITY,
        offset_m=OFFSET,
        place_position_m=plate,
        place_above_m=0.030,
    )
    assert not isinstance(planned, str) and not isinstance(lift, str)
    apex = place_apex_z_m(GRASP[2], plate[2], 0.030)
    assert planned[2].position_m == pytest.approx((GRASP[0], GRASP[1], apex))
    assert lift[0] == pytest.approx((GRASP[0], GRASP[1], apex))


def test_module_does_not_invent_a_spline_or_time_parameter() -> None:
    source = (PKG / "rokey_p2_task" / "grasp_path.py").read_text(encoding="utf-8")
    worker = (PKG / "rokey_p2_task" / "worker.py").read_text(encoding="utf-8")
    assert "toppra" not in source.lower()
    assert "numpy" not in source
    assert "amovel(" not in source
    assert "derive_pick_pose" in worker


def test_use_case_still_stops_for_preclose_between_the_two_moves() -> None:
    """Blending APPROACH into DESCEND would skip the DESCEND wait. Fly-by is gather."""

    text = (ROOT / "src" / "rokey_p2" / "application" / "pick_and_place.py").read_text(
        encoding="utf-8"
    )
    execute = text.split("async def _execute", 1)[1]
    assert "asyncio.gather" in execute
    assert execute.index("MotionStage.PRE_GRASP") < execute.index("PickAndPlaceStep.DESCEND")
    assert execute.index("gripper.preclose") < execute.index("PickAndPlaceStep.DESCEND")
