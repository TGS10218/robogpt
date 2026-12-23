"""Stage geometry for the P&P worker. No rclpy."""

from __future__ import annotations

import ast
import math
import sys
from pathlib import Path

import pytest

from rokey_p2.adapters.ros.transform import BASE_FRAME as WEB_BASE

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "ros2" / "rokey_p2_task"
if str(PKG) not in sys.path:
    sys.path.insert(0, str(PKG))

from rokey_p2_task.poses import (  # noqa: E402
    LIFT_BASE_Z_M,
    approach_retreat_position,
    backed_off,
    geodesic_rad,
    parallel_gripper_yaw_twin,
    place_apex_z_m,
    rotate,
    shortest_parallel_orientation,
    stage_pose,
    tool_z,
    vertical_world_approach,
    z_apex_m,
)
from rokey_p2_task.topics import (  # noqa: E402
    BASE_FRAME,
    EXECUTE_MOTION_STAGE_SERVICE,
)

IDENTITY = (0.0, 0.0, 0.0, 1.0)


def test_identity_backup_decreases_z() -> None:
    position = backed_off((0.1, -0.02, 0.4), IDENTITY, 0.1)
    assert position == pytest.approx((0.1, -0.02, 0.3))


def test_lift_raises_along_base_plus_z_not_the_approach_backup() -> None:
    """Live LIFT used to retrace PRE_GRASP (tool −Z × offset). That is not a lift."""

    grasp = (0.0, 0.0, 0.5)
    pre = stage_pose("pre_grasp", position_m=grasp, orientation_xyzw=IDENTITY, offset_m=0.1)
    lift = stage_pose("lift", position_m=grasp, orientation_xyzw=IDENTITY, offset_m=0.1)
    assert not isinstance(pre, str) and not isinstance(lift, str)
    assert pre[0] == pytest.approx((0.0, 0.0, 0.4))
    assert lift[0] == pytest.approx((0.0, 0.0, 0.5 + LIFT_BASE_Z_M))
    assert lift[0] != pytest.approx(pre[0])
    assert lift[1] == pytest.approx(IDENTITY)


def test_approach_and_retreat_share_tool_z_not_base_z() -> None:
    tilt = (0.0, math.sin(math.radians(21.0) / 2.0), 0.0, math.cos(math.radians(21.0) / 2.0))
    grasp = (0.2, -0.05, 0.40)
    offset = 0.10
    pre = stage_pose("pre_grasp", position_m=grasp, orientation_xyzw=tilt, offset_m=offset)
    retreat = stage_pose("retract", position_m=grasp, orientation_xyzw=tilt, offset_m=offset)
    lift = stage_pose("lift", position_m=grasp, orientation_xyzw=tilt, offset_m=offset)
    shared = approach_retreat_position(grasp, tilt, offset)
    assert not isinstance(pre, str) and not isinstance(retreat, str)
    assert not isinstance(lift, str)
    assert pre[0] == pytest.approx(retreat[0])
    assert pre[0] == pytest.approx(shared)
    assert lift[0] != pytest.approx(pre[0])
    assert lift[0] == pytest.approx((grasp[0], grasp[1], grasp[2] + LIFT_BASE_Z_M))


def test_grasp_is_the_candidate_pose() -> None:
    got = stage_pose("grasp", position_m=(0.1, 0.2, 0.3), orientation_xyzw=IDENTITY, offset_m=0.05)
    assert got[0] == pytest.approx((0.1, 0.2, 0.3), abs=1e-4)


def test_grasp_zero_offset_matches_vision_xyz_to_a_tenth_mm() -> None:
    """DESCEND must land on the candidate; a non-zero offset here is tool-Z back-off."""

    vision = (0.4123, -0.0817, 0.2564)
    tilt = (0.0, math.sin(math.radians(21.0) / 2.0), 0.0, math.cos(math.radians(21.0) / 2.0))
    got = stage_pose(
        "grasp",
        position_m=vision,
        orientation_xyzw=tilt,
        offset_m=0.08,
        grasp_z_offset_m=0.0,
    )
    assert not isinstance(got, str)
    assert got[0] == pytest.approx(vision, abs=1e-4)
    assert backed_off(vision, tilt, 0.0) == pytest.approx(vision, abs=1e-9)


def test_grasp_backs_off_by_remaining_pad_z_travel() -> None:
    got = stage_pose(
        "grasp",
        position_m=(0.1, 0.2, 0.3),
        orientation_xyzw=IDENTITY,
        offset_m=0.05,
        grasp_z_offset_m=0.0035,
    )
    assert got[0] == pytest.approx((0.1, 0.2, 0.2965))


def test_place_is_refused_while_grasp_only() -> None:
    refusal = stage_pose(
        "place", position_m=(0.0, 0.0, 0.0), orientation_xyzw=IDENTITY, offset_m=0.1
    )
    assert refusal == "place is not configured (grasp-only)"


def test_a_non_positive_offset_is_refused() -> None:
    assert isinstance(
        stage_pose("grasp", position_m=(0.0, 0.0, 0.0), orientation_xyzw=IDENTITY, offset_m=0.0),
        str,
    )


def test_the_service_name_is_the_one_the_web_adapter_calls() -> None:
    adapter = (ROOT / "src" / "rokey_p2" / "adapters" / "ros" / "pick_and_place.py").read_text(
        encoding="utf-8"
    )
    assert f'EXECUTE_MOTION_STAGE_SERVICE = "{EXECUTE_MOTION_STAGE_SERVICE}"' in adapter


def test_the_base_frame_matches_the_transform_adapter() -> None:
    assert BASE_FRAME == WEB_BASE == "base_link"


def test_pre_grasp_to_grasp_is_along_tool_z() -> None:
    """Local Cartesian approach: same orientation, displacement = −offset · ẑ."""

    grasp = (0.2, -0.05, 0.4)
    tilt = (0.0, math.sin(math.radians(20.0) / 2.0), 0.0, math.cos(math.radians(20.0) / 2.0))
    pre = stage_pose("pre_grasp", position_m=grasp, orientation_xyzw=tilt, offset_m=0.05)
    at = stage_pose("grasp", position_m=grasp, orientation_xyzw=tilt, offset_m=0.05)
    assert not isinstance(pre, str)
    assert not isinstance(at, str)
    assert pre[1] == pytest.approx(at[1])
    delta = tuple(g - p for g, p in zip(at[0], pre[0], strict=True))
    axis = backed_off((0.0, 0.0, 0.0), tilt, -1.0)
    length = math.sqrt(sum(v * v for v in delta))
    assert length == pytest.approx(0.05)
    unit = tuple(v / length for v in delta)
    assert unit == pytest.approx(axis)


def test_worker_applies_stage_limits_before_move_line() -> None:
    text = (PKG / "rokey_p2_task" / "worker.py").read_text(encoding="utf-8")
    assert text.index("ratios_for_stage") < text.index("MoveLine.Request")
    assert "move.speed_ratio = speed_ratio" in text
    assert "float(request.speed_ratio)" in text


def _rz(deg: float) -> tuple[float, float, float, float]:
    half = math.radians(deg) / 2.0
    return (0.0, 0.0, math.sin(half), math.cos(half))


def test_yaw_twin_keeps_tool_z_and_flips_the_jaws() -> None:
    pose = _rz(40.0)
    twin = parallel_gripper_yaw_twin(pose)
    assert tool_z(twin) == pytest.approx(tool_z(pose))
    jaw = (1.0, 0.0, 0.0)
    assert rotate(twin, jaw) == pytest.approx(tuple(-v for v in rotate(pose, jaw)))
    twice = parallel_gripper_yaw_twin(twin)
    # q and -q are the same attitude; two 180° flips return ±original.
    assert geodesic_rad(twice, pose) == pytest.approx(0.0)


def test_shortest_twin_avoids_the_176_degree_hop() -> None:
    """T-SAFE R2–R4: one unsigned-PCA send turned J6 by 176°."""

    current = IDENTITY
    long_way = _rz(176.0)
    chosen = shortest_parallel_orientation(current, long_way)
    assert not isinstance(chosen, str)
    assert geodesic_rad(current, chosen) == pytest.approx(math.radians(4.0), abs=1e-9)
    assert geodesic_rad(chosen, _rz(-4.0)) == pytest.approx(0.0)


def test_shortest_twin_keeps_a_pose_already_near_the_wrist() -> None:
    current = IDENTITY
    near = _rz(10.0)
    chosen = shortest_parallel_orientation(current, near)
    assert chosen == near


def test_q_and_neg_q_are_the_same_attitude() -> None:
    current = IDENTITY
    near = _rz(10.0)
    flipped_cover = tuple(-v for v in near)
    chosen = shortest_parallel_orientation(current, flipped_cover)
    assert not isinstance(chosen, str)
    assert geodesic_rad(current, chosen) == pytest.approx(math.radians(10.0))


def test_equal_distance_keeps_the_vision_pose() -> None:
    current = IDENTITY
    ninety = _rz(90.0)
    chosen = shortest_parallel_orientation(current, ninety)
    assert chosen == ninety


def test_non_unit_current_orientation_is_refused() -> None:
    problem = shortest_parallel_orientation((2.0, 0.0, 0.0, 0.0), IDENTITY)
    assert isinstance(problem, str)
    assert "current tool orientation" in problem


def test_worker_does_not_add_a_second_grasp_z_offset() -> None:
    """Lesson 0909 §12: the worker forwards the request; it does not invent mm."""

    text = (PKG / "rokey_p2_task" / "worker.py").read_text(encoding="utf-8")
    execute = text.split("def _on_execute", 1)[1]
    assert execute.count("grasp_z_offset_m=") == 1
    assert "grasp_z_offset_m=float(request.grasp_z_offset_m)" in execute
    assert "GRASP_INSERT_M" not in text
    assert "_preclose_pad" not in text


def test_worker_picks_the_shorter_twin_from_live_posx() -> None:
    text = (PKG / "rokey_p2_task" / "worker.py").read_text(encoding="utf-8")
    execute = text.split("def _on_execute", 1)[1]
    assert "vertical_world_approach" not in execute
    assert execute.index("keep_grasp_orientation") < execute.index("derived = derive_pick_pose")
    assert execute.index("derived = derive_pick_pose") < execute.index(
        "shortest_parallel_orientation"
    )
    assert text.index("shortest_parallel_orientation") < text.index("MoveLine.Request")
    assert "tcp_orientation_xyzw" in text
    assert "self._live_posx" in text.split("def _current_tool_orientation", 1)[1]
    # Capture freeze must not be the twin's live wrist.
    assert "freeze_capture_posx" in execute
    current = text.split("def _current_tool_orientation", 1)[1]
    assert "for_stamp" not in current.split("def main", 1)[0]
    assert "freeze_capture_posx" not in current.split("def main", 1)[0]


def test_vertical_approach_points_tool_z_down() -> None:
    """09-09 practice 4/4: tool Z = (0,0,−1), close axis stays in XY."""

    tilt = (0.0, math.sin(math.radians(21.0) / 2.0), 0.0, math.cos(math.radians(21.0) / 2.0))
    got = vertical_world_approach(tilt)
    assert not isinstance(got, str)
    assert tool_z(got) == pytest.approx((0.0, 0.0, -1.0))
    close = rotate(got, (1.0, 0.0, 0.0))
    assert close[2] == pytest.approx(0.0, abs=1e-9)
    pre = stage_pose("pre_grasp", position_m=(0.2, -0.05, 0.4), orientation_xyzw=got, offset_m=0.1)
    assert not isinstance(pre, str)
    assert pre[0][2] == pytest.approx(0.5)


def test_vertical_approach_matches_the_practice_yaw0() -> None:
    practice = (0.7071067811865476, 0.7071067811865476, 0.0, 0.0)
    got = vertical_world_approach(practice)
    assert not isinstance(got, str)
    assert geodesic_rad(got, practice) == pytest.approx(0.0, abs=1e-9)


def test_a_vertical_close_axis_is_refused() -> None:
    # Identity: close axis = +X, not vertical — use tool X along world Z.
    along_z = (0.0, math.sin(math.pi / 4.0), 0.0, math.cos(math.pi / 4.0))  # Ry(90): X → −Z
    # Ry(90): (x,y,z,w)=(0, sin45, 0, cos45). X goes to Z or -Z.
    problem = vertical_world_approach(along_z)
    assert isinstance(problem, str)
    assert "vertical" in problem


def test_place_stages_go_to_the_configured_point_and_keep_the_attitude() -> None:
    """PLACE_ABOVE is straight above PLACE along base +Z; the grasp attitude rides along."""

    plate = (0.3306, 0.0735, 0.0726)
    above = stage_pose(
        "place_above",
        position_m=(0.1, 0.2, 0.3),
        orientation_xyzw=IDENTITY,
        offset_m=0.1,
        place_position_m=plate,
        place_above_m=0.030,
    )
    place = stage_pose(
        "place",
        position_m=(0.1, 0.2, 0.3),
        orientation_xyzw=IDENTITY,
        offset_m=0.1,
        place_position_m=plate,
        place_above_m=0.030,
    )
    assert not isinstance(above, str) and not isinstance(place, str)
    # Pick at z=0.3 beats box_top+50 mm (0.1226) and the 30 mm YAML hover.
    assert above[0] == pytest.approx((0.3306, 0.0735, 0.350))
    assert place[0] == pytest.approx(plate)
    assert above[1] == IDENTITY and place[1] == IDENTITY


def test_place_apex_clears_the_box_rim_and_the_pick() -> None:
    """Z_apex = max(Z_box_top + 0.050, Z_pick + 0.050). YAML hover cannot cut that."""

    assert place_apex_z_m(0.3, 0.0726, 0.030) == pytest.approx(0.350)
    assert place_apex_z_m(0.1, 0.2, 0.030) == pytest.approx(0.250)
    assert place_apex_z_m(0.1, 0.0726, 0.20) == pytest.approx(0.2726)
    assert z_apex_m(0.150, 0.0026) == pytest.approx(0.200)
    assert z_apex_m(0.150, 0.180) == pytest.approx(0.230)


def test_lift_with_place_goes_to_the_apex_at_pick_xy() -> None:
    plate = (0.3306, 0.0735, 0.0726)
    pick = (0.1, 0.2, 0.3)
    lift = stage_pose(
        "lift",
        position_m=pick,
        orientation_xyzw=IDENTITY,
        offset_m=0.1,
        place_position_m=plate,
        place_above_m=0.030,
    )
    grasp_only = stage_pose("lift", position_m=pick, orientation_xyzw=IDENTITY, offset_m=0.1)
    assert not isinstance(lift, str) and not isinstance(grasp_only, str)
    assert lift[0] == pytest.approx((0.1, 0.2, 0.350))
    assert grasp_only[0] == pytest.approx((0.1, 0.2, 0.3 + LIFT_BASE_Z_M))


def test_place_without_a_positive_approach_height_is_refused() -> None:
    refusal = stage_pose(
        "place_above",
        position_m=(0.0, 0.0, 0.0),
        orientation_xyzw=IDENTITY,
        offset_m=0.1,
        place_position_m=(0.3, 0.0, 0.1),
        place_above_m=0.0,
    )
    assert refusal == "place_above_mm must be a positive finite number"


def test_descend_alias_keeps_vision_z_at_zero_offset() -> None:
    vision = (0.4123, -0.0817, 0.2564)
    tilt = (0.0, math.sin(math.radians(21.0) / 2.0), 0.0, math.cos(math.radians(21.0) / 2.0))
    grasp = stage_pose(
        "grasp",
        position_m=vision,
        orientation_xyzw=tilt,
        offset_m=0.08,
        grasp_z_offset_m=0.0,
    )
    descend = stage_pose(
        "descend",
        position_m=vision,
        orientation_xyzw=tilt,
        offset_m=0.08,
        grasp_z_offset_m=0.0,
    )
    assert not isinstance(grasp, str) and not isinstance(descend, str)
    assert descend[0] == pytest.approx(vision, abs=1e-4)
    assert descend[0][2] == pytest.approx(vision[2], abs=1e-9)
    assert descend[0] == pytest.approx(grasp[0])
    assert LIFT_BASE_Z_M == pytest.approx(0.050)


def test_worker_preclose_gate_and_after_lift_none_are_safe() -> None:
    tree = ast.parse((PKG / "rokey_p2_task" / "worker.py").read_text(encoding="utf-8"))
    namespace: dict = {"math": math}
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name in {
            "_preclose_clears_object",
            "_verify_after_lift",
        }:
            exec(
                compile(
                    "from __future__ import annotations\n" + ast.unparse(node),
                    "worker.py",
                    "exec",
                ),
                namespace,
            )
    clears = namespace["_preclose_clears_object"]
    verify = namespace["_verify_after_lift"]
    clears(measured_m=0.060, object_width_m=0.040)
    with pytest.raises(ValueError, match="narrower than the object"):
        clears(measured_m=0.005, object_width_m=0.040)
    verify(None)
    verify(object())
