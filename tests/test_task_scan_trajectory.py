"""Four-corner table scan. No rclpy. Blend radius is not on MoveLine.srv."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TASK_PKG = ROOT / "ros2" / "rokey_p2_task"
ROBOT_PKG = ROOT / "ros2" / "rokey_p2_robot"
for path in (TASK_PKG, ROBOT_PKG):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from rokey_p2_robot.dispatch import SPEED_RATIO_MAX, SPEED_RATIO_MIN, WorkspaceBox  # noqa: E402
from rokey_p2_task.poses import tool_z  # noqa: E402
from rokey_p2_task.scan_trajectory import (  # noqa: E402
    SCAN_CLEARANCE_M,
    SCAN_SPEED_RATIO,
    SCAN_TIMEOUT_MS,
    TOOL_Z_DOWN,
    corners,
    plan_scan,
    rectangle,
    scan_corners,
    scan_orientation,
    scan_z_m,
)
from rokey_p2_task.topics import SCAN_3D_MAP_SERVICE  # noqa: E402

BOX = WorkspaceBox(min_m=(0.10, -0.60, -0.02), max_m=(0.80, 0.60, 0.90))
TABLE_Z = 0.010
RECT = rectangle(
    x_min_m=0.20,
    x_max_m=0.50,
    y_min_m=-0.20,
    y_max_m=0.20,
    table_z_m=TABLE_Z,
)
SRV = ROOT / "ros2" / "rokey_p2_interfaces" / "srv" / "MoveLine.srv"
SCAN_PY = TASK_PKG / "rokey_p2_task" / "scan_trajectory.py"
WORKER_PY = TASK_PKG / "rokey_p2_task" / "scan_worker.py"
SETUP_PY = TASK_PKG / "setup.py"


def test_scan_z_is_table_plus_clearance() -> None:
    assert SCAN_CLEARANCE_M == pytest.approx(0.350)
    assert scan_z_m(TABLE_Z) == pytest.approx(TABLE_Z + 0.350)


def test_the_four_corners_are_the_rectangle_in_order() -> None:
    assert not isinstance(RECT, str)
    p1, p2, p3, p4 = corners(RECT)
    z = TABLE_Z + SCAN_CLEARANCE_M
    assert p1 == pytest.approx((0.20, -0.20, z))
    assert p2 == pytest.approx((0.50, -0.20, z))
    assert p3 == pytest.approx((0.50, 0.20, z))
    assert p4 == pytest.approx((0.20, 0.20, z))
    assert scan_corners(x_min_m=0.20, x_max_m=0.50, y_min_m=-0.20, y_max_m=0.20, z_scan_m=z) == (
        p1,
        p2,
        p3,
        p4,
    )


def test_planned_corners_stay_inside_the_workspace() -> None:
    assert not isinstance(RECT, str)
    planned = plan_scan(RECT, BOX)
    assert not isinstance(planned, str)
    assert [item.name for item in planned] == ["P1", "P2", "P3", "P4"]
    for waypoint in planned:
        assert BOX.outside(waypoint.position_m) is None
        assert waypoint.position_m[2] == pytest.approx(TABLE_Z + SCAN_CLEARANCE_M)


def test_a_corner_past_the_box_is_refused() -> None:
    assert not isinstance(RECT, str)
    tight = WorkspaceBox(min_m=(0.10, -0.60, -0.02), max_m=(0.40, 0.60, 0.90))
    refusal = plan_scan(RECT, tight)
    assert isinstance(refusal, str)
    assert "P2" in refusal
    assert "outside" in refusal


def test_an_empty_rectangle_is_refused() -> None:
    refusal = rectangle(
        x_min_m=0.5,
        x_max_m=0.5,
        y_min_m=-0.1,
        y_max_m=0.1,
        table_z_m=TABLE_Z,
    )
    assert refusal == "scan rectangle is empty"


def test_tool_z_points_world_down() -> None:
    assert tool_z(TOOL_Z_DOWN) == pytest.approx((0.0, 0.0, -1.0))
    attitude = scan_orientation(0.0)
    assert attitude == TOOL_Z_DOWN
    tilted = scan_orientation(15.0)
    assert not isinstance(tilted, str)
    down = tool_z(tilted)
    assert down[2] < 0.0
    assert scan_orientation(21.0) == "scan tilt must be within ±20 deg"


def test_scan_speed_is_the_fast_end_of_the_locked_band() -> None:
    """0.6 was asked for. The MoveLine gate refuses anything above 0.5."""

    assert SPEED_RATIO_MIN <= SCAN_SPEED_RATIO <= SPEED_RATIO_MAX
    assert SCAN_SPEED_RATIO == pytest.approx(0.4)
    assert SCAN_SPEED_RATIO < 0.6
    assert SCAN_TIMEOUT_MS == 20_000


def test_move_line_has_no_blend_radius() -> None:
    text = SRV.read_text(encoding="utf-8")
    names = []
    request, _sep, _response = text.partition("---")
    for raw in request.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) >= 2:
            names.append(parts[-1])
    assert "radius" not in names
    assert "blend" not in names
    source = SCAN_PY.read_text(encoding="utf-8")
    assert "R_blend" not in source
    assert "blend_radius" not in source


def test_the_worker_serves_the_name_web_api_calls() -> None:
    """The two halves of the scan are in different packages and different PRs.

    09-10 21:35 실기: the worker advertised `/rokey/task/scan_workspace` while
    web-api called `/rokey/task/scan_3d_map`, so 「3D 맵핑 스캔」 answered
    "service did not answer" and the runtime latched — the grasp practice was
    locked until a 「런타임 중지」. Neither package's own tests could see it,
    because each pinned its own string. This one ties them, and to the
    architecture contract that names the service.
    """

    from rokey_p2.adapters.ros.scan_3d_map import SCAN_3D_MAP_SERVICE as WEB_SIDE

    assert SCAN_3D_MAP_SERVICE == WEB_SIDE
    contract = ROOT / "docs" / "architecture" / "system_interfaces.md"
    assert f"`{SCAN_3D_MAP_SERVICE}`" in contract.read_text(encoding="utf-8")


def test_scan_does_not_lookup_tf() -> None:
    for path in (SCAN_PY, WORKER_PY):
        text = path.read_text(encoding="utf-8")
        assert "lookup_transform" not in text
        assert "Time(0)" not in text


def test_the_worker_is_a_trigger_that_settles_four_moves_then_homes() -> None:
    text = WORKER_PY.read_text(encoding="utf-8")
    assert "SCAN_3D_MAP_SERVICE" in text or "/rokey/task/scan_3d_map" in text
    assert SCAN_3D_MAP_SERVICE == "/rokey/task/scan_3d_map"
    assert "std_srvs" in text
    assert "Trigger" in text
    assert "has_surface_floor = True" in text
    assert "KIND_HOME" in text
    assert "trigger_scan" not in text
    assert "SEAT_FLOOR_M" not in text
    assert "scan_workspace_worker = rokey_p2_task.scan_worker:main" in SETUP_PY.read_text(
        encoding="utf-8"
    )
    tree = ast.parse(text)
    moves = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and node.attr == "call_async"
    ]
    assert moves, "the worker never calls MoveLine"
    xml = (TASK_PKG / "package.xml").read_text(encoding="utf-8")
    assert "<depend>std_srvs</depend>" in xml


def test_the_worker_does_not_invent_a_custom_scan_srv() -> None:
    interfaces = ROOT / "ros2" / "rokey_p2_interfaces"
    names = [path.name for path in (interfaces / "srv").glob("*.srv")]
    assert "ScanWorkspace.srv" not in names
    assert "TriggerScan.srv" not in names
