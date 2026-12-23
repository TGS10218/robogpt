"""Grasp-tool ±Z approach, wired in the worker."""

from __future__ import annotations

import ast
import math
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "ros2" / "rokey_p2_task"
if str(PKG) not in sys.path:
    sys.path.insert(0, str(PKG))

from rokey_p2_task.poses import (  # noqa: E402
    LIFT_BASE_Z_M,
    stage_pose,
    tool_z,
    vertical_world_approach,
)
from rokey_p2_task.tool_frame_approach import (  # noqa: E402
    derive_stage,
    keep_grasp_orientation,
)

WORKER = PKG / "rokey_p2_task" / "worker.py"
MODULE = PKG / "rokey_p2_task" / "tool_frame_approach.py"

TILT = (0.0, math.sin(math.radians(20.0) / 2.0), 0.0, math.cos(math.radians(20.0) / 2.0))
GRASP = (0.2, -0.05, 0.4)
OFFSET = 0.10


def test_keep_orientation_is_not_world_down() -> None:
    kept = keep_grasp_orientation(TILT)
    flat = vertical_world_approach(TILT)
    assert not isinstance(kept, str)
    assert not isinstance(flat, str)
    assert kept == pytest.approx(TILT)
    assert tool_z(kept) != pytest.approx(tool_z(flat))
    assert tool_z(flat) == pytest.approx((0.0, 0.0, -1.0))


def test_keep_orientation_returns_a_unit_quaternion() -> None:
    scaled = tuple(0.98 * value for value in TILT)
    kept = keep_grasp_orientation(scaled)
    assert not isinstance(kept, str)
    norm = math.sqrt(sum(value * value for value in kept))
    assert norm == pytest.approx(1.0)


def test_pre_grasp_is_offset_along_tool_minus_z() -> None:
    pre = derive_stage("pre_grasp", position_m=GRASP, orientation_xyzw=TILT, offset_m=OFFSET)
    assert not isinstance(pre, str)
    axis = tool_z(TILT)
    expected = tuple(GRASP[i] - OFFSET * axis[i] for i in range(3))
    assert pre[0] == pytest.approx(expected)
    assert pre[1] == pytest.approx(TILT)


def test_pre_grasp_to_grasp_is_tool_plus_z() -> None:
    pre = derive_stage("pre_grasp", position_m=GRASP, orientation_xyzw=TILT, offset_m=OFFSET)
    at = derive_stage("grasp", position_m=GRASP, orientation_xyzw=TILT, offset_m=OFFSET)
    assert not isinstance(pre, str)
    assert not isinstance(at, str)
    delta = tuple(at[0][i] - pre[0][i] for i in range(3))
    axis = tool_z(TILT)
    assert delta == pytest.approx(tuple(OFFSET * axis[i] for i in range(3)))
    assert at[0] == pytest.approx(GRASP)


def test_tilted_pre_grasp_moves_xy_unlike_world_flatten() -> None:
    pre = derive_stage("pre_grasp", position_m=GRASP, orientation_xyzw=TILT, offset_m=OFFSET)
    flat = vertical_world_approach(TILT)
    assert not isinstance(pre, str)
    assert not isinstance(flat, str)
    world = stage_pose("pre_grasp", position_m=GRASP, orientation_xyzw=flat, offset_m=OFFSET)
    assert not isinstance(world, str)
    assert pre[0][0] != pytest.approx(world[0][0])
    assert world[0][0] == pytest.approx(GRASP[0])
    assert world[0][1] == pytest.approx(GRASP[1])


def test_lift_is_fifty_mm_along_base_plus_z() -> None:
    lifted = derive_stage("lift", position_m=GRASP, orientation_xyzw=TILT, offset_m=OFFSET)
    tool_backup = stage_pose("pre_grasp", position_m=GRASP, orientation_xyzw=TILT, offset_m=OFFSET)
    assert not isinstance(lifted, str)
    assert not isinstance(tool_backup, str)
    assert LIFT_BASE_Z_M == pytest.approx(0.050)
    assert lifted[0] == pytest.approx((GRASP[0], GRASP[1], GRASP[2] + 0.050))
    assert lifted[1] == pytest.approx(TILT)
    assert lifted[0] != pytest.approx(tool_backup[0])


def test_descend_matches_vision_xyz() -> None:
    at = derive_stage(
        "descend", position_m=GRASP, orientation_xyzw=TILT, offset_m=OFFSET, grasp_z_offset_m=0.0
    )
    grasp = derive_stage(
        "grasp", position_m=GRASP, orientation_xyzw=TILT, offset_m=OFFSET, grasp_z_offset_m=0.0
    )
    assert not isinstance(at, str) and not isinstance(grasp, str)
    assert at[0] == pytest.approx(GRASP)
    assert at[0] == pytest.approx(grasp[0])


def test_lift_does_not_invent_home() -> None:
    """1단계는 LIFT 뒤 DONE. Cartesian LIFT 모듈이 HOME 을 부르지 않는다."""

    source = MODULE.read_text(encoding="utf-8")
    assert "HOME is not issued here" in source
    tree = ast.parse(source)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.Import):
            imported.update(alias.name.split(".", 1)[0] for alias in node.names)
    assert "vertical_world_approach" not in imported
    assert "RobotCommandKind" not in imported
    use_case = (ROOT / "src" / "rokey_p2" / "application" / "pick_and_place.py").read_text(
        encoding="utf-8"
    )
    execute = use_case.split("async def _execute", 1)[1]
    lift_at = execute.index("PickAndPlaceStep.LIFT")
    done_gate = execute.index("if self.config.place_pose_mm is None")
    assert lift_at < done_gate
    assert "HOME" not in execute[lift_at:done_gate]


def test_worker_keeps_the_grasp_quaternion() -> None:
    text = WORKER.read_text(encoding="utf-8")
    execute = text.split("def _on_execute", 1)[1]
    assert "keep_grasp_orientation" in execute
    assert "vertical_world_approach" not in execute
    assert "derive_pick_pose" in execute
    assert "tool_frame_approach" in text
