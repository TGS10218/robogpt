"""T-QA-3DMAP — 4포인트 직사각형 스캔 궤적이 WorkspaceBox 안에만 있는지.

Z_scan = 테이블 Z + 0.350 m. 코너 블렌드 50 mm 는 직사각형 안에 남고,
네 점 모두 같은 안전 높이다. 구현을 고치지 않는다.

스캔 플래너 모듈이 없으면 지시서의 P1–P4 가 게이트를 통과하는지를 잠그고,
프로덕션 플래너가 생기면 그 출력을 같은 상자에 통과시킨다.
"""

from __future__ import annotations

import importlib
import math
import sys
from collections.abc import Callable, Sequence

import pytest
from harness import ROOT

ROBOT_PKG = ROOT / "ros2" / "rokey_p2_robot"
TASK_PKG = ROOT / "ros2" / "rokey_p2_task"
for _pkg in (ROBOT_PKG, TASK_PKG):
    if str(_pkg) not in sys.path:
        sys.path.insert(0, str(_pkg))

from rokey_p2_robot.dispatch import (  # noqa: E402
    MoveLineRequest,
    WorkspaceBox,
    move_line_problem,
)
from rokey_p2_task.poses import tool_z, vertical_world_approach  # noqa: E402

ENVELOPE_MIN_M = (0.10, -0.60, -0.02)
ENVELOPE_MAX_M = (0.80, 0.60, 0.90)
TABLE_Z_M = 0.000
SCAN_CLEARANCE_M = 0.350
Z_SCAN_M = TABLE_Z_M + SCAN_CLEARANCE_M
BLEND_RADIUS_M = 0.050
# 상자 경계에 붙이지 않는다. 블렌드 50 mm 가 XY 로 밀려도 안에 남게 안쪽.
X_MIN_M, X_MAX_M = 0.20, 0.70
Y_MIN_M, Y_MAX_M = -0.40, 0.40
BASE = "base_link"
IDENTITY = (0.0, 0.0, 0.0, 1.0)

_SCAN_MODULES = ("rokey_p2_task.scan_trajectory", "rokey_p2_task.scan_worker")
_SCAN_FUNCS = (
    "plan_scan_rectangle",
    "scan_corners",
    "four_point_scan",
    "scan_waypoints",
    "plan_four_point_scan",
)


def _workspace() -> WorkspaceBox:
    return WorkspaceBox(min_m=ENVELOPE_MIN_M, max_m=ENVELOPE_MAX_M, surface_floor_m=TABLE_Z_M)


def _specified_corners() -> tuple[tuple[float, float, float], ...]:
    z_m = Z_SCAN_M
    return (
        (X_MIN_M, Y_MIN_M, z_m),
        (X_MAX_M, Y_MIN_M, z_m),
        (X_MAX_M, Y_MAX_M, z_m),
        (X_MIN_M, Y_MAX_M, z_m),
    )


def _discover_scan_planner() -> Callable[..., object] | None:
    for mod_name in _SCAN_MODULES:
        try:
            module = importlib.import_module(mod_name)
        except ImportError:
            continue
        for name in _SCAN_FUNCS:
            fn = getattr(module, name, None)
            if callable(fn):
                return fn
    return None


def _positions_from(result: object) -> list[tuple[float, float, float]]:
    if result is None or isinstance(result, str):
        pytest.fail(f"scan planner returned no corners: {result!r}")
    if not isinstance(result, Sequence):
        pytest.fail(f"scan planner returned a non-sequence: {result!r}")
    points: list[tuple[float, float, float]] = []
    for item in result:
        if isinstance(item, Sequence) and not hasattr(item, "position_m") and len(item) >= 3:
            points.append((float(item[0]), float(item[1]), float(item[2])))
            continue
        pos = getattr(item, "position_m", None)
        if pos is None and hasattr(item, "pose"):
            pos = getattr(item.pose, "position_m", None)
        if pos is None:
            pytest.fail(f"scan waypoint {item!r} has no position_m")
        points.append((float(pos[0]), float(pos[1]), float(pos[2])))
    return points


def _corners() -> list[tuple[float, float, float]]:
    planner = _discover_scan_planner()
    if planner is None:
        return list(_specified_corners())
    try:
        return _positions_from(
            planner(
                x_min_m=X_MIN_M,
                x_max_m=X_MAX_M,
                y_min_m=Y_MIN_M,
                y_max_m=Y_MAX_M,
                z_scan_m=Z_SCAN_M,
            )
        )
    except TypeError:
        try:
            return _positions_from(planner())
        except TypeError as error:
            pytest.fail(f"scan planner {planner!r} signature mismatch: {error}")


def _downward() -> tuple[float, float, float, float]:
    attitude = vertical_world_approach(IDENTITY)
    assert not isinstance(attitude, str)
    return attitude


def _request(position_m: tuple[float, float, float]) -> MoveLineRequest:
    return MoveLineRequest(
        frame_id=BASE,
        stamp_sec=1788,
        stamp_nanosec=500,
        position_m=position_m,
        orientation_xyzw=_downward(),
        speed_ratio=0.5,
        accel_ratio=0.4,
        timeout_ms=8000,
    )


def test_workspace_box_ast_guard_still_holds() -> None:
    from test_workspace_gate import test_workspace_box_does_not_call_min_max_or_clamp

    test_workspace_box_does_not_call_min_max_or_clamp()


def test_four_scan_corners_lie_inside_the_workspace_box() -> None:
    box = _workspace()
    corners = _corners()
    assert len(corners) >= 4
    for index, point in enumerate(corners[:4]):
        refusal = box.outside(point)
        assert refusal is None, f"P{index + 1} {point} is outside: {refusal}"
        problem = move_line_problem(_request(point), base_frame=BASE, workspace=box)
        assert problem is None, f"P{index + 1} MoveLine refused: {problem}"


def test_scan_height_is_350_mm_above_the_table_not_the_mechanical_floor() -> None:
    box = _workspace()
    corners = _corners()[:4]
    zs = [point[2] for point in corners]
    assert max(zs) - min(zs) < 1e-6, "scan corners must share one Z_scan"
    z_scan = zs[0]
    assert z_scan == pytest.approx(Z_SCAN_M, abs=1e-6)
    assert z_scan == pytest.approx(box.z_floor_m + SCAN_CLEARANCE_M)
    assert z_scan > box.z_floor_m
    assert z_scan < ENVELOPE_MAX_M[2]
    # 도달 하한 -20 mm 로 스캔하면 테이블을 들이받는다.
    assert z_scan != pytest.approx(ENVELOPE_MIN_M[2])


def test_blend_radius_stays_inside_the_scan_rectangle() -> None:
    """R_blend = 50 mm. 축정렬 직사각형이면 라운드는 AABB 안이고, AABB 는 상자 안."""

    width = X_MAX_M - X_MIN_M
    depth = Y_MAX_M - Y_MIN_M
    assert BLEND_RADIUS_M < min(width, depth) / 2.0
    box = _workspace()
    for x_m in (X_MIN_M + BLEND_RADIUS_M, X_MAX_M - BLEND_RADIUS_M):
        for y_m in (Y_MIN_M + BLEND_RADIUS_M, Y_MAX_M - BLEND_RADIUS_M):
            assert box.outside((x_m, y_m, Z_SCAN_M)) is None


def test_scan_attitude_keeps_tool_z_pointing_down() -> None:
    down = _downward()
    axis = tool_z(down)
    assert math.hypot(*axis) == pytest.approx(1.0, abs=1e-6)
    assert axis[2] == pytest.approx(-1.0, abs=0.02)
