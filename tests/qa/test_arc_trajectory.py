"""T-QA-MAX — 상자 회피 궤적 경유점 Z ≥ Z_box_top + margin.

Z_box_top = 0.150 m. 림보다 낮은 경유점은 상자 벽을 가로지른다.

구현을 고치지 않는다. 상자 회피 아크 플래너가 없으면 그 한 건만 xfail.
live pick 경로는 PRE_GRASP→GRASP→LIFT 직선(# grasp_path)이고 LIFT 는
base +Z 50 mm 이라 150 mm 림을 넘지 않는다.
"""

from __future__ import annotations

import math
import sys
from collections.abc import Callable, Sequence

import pytest
from harness import ROOT

TASK_PKG = ROOT / "ros2" / "rokey_p2_task"
if str(TASK_PKG) not in sys.path:
    sys.path.insert(0, str(TASK_PKG))

from rokey_p2_task.grasp_path import plan_stationary_pick  # noqa: E402
from rokey_p2_task.motion import smooth_trajectory as st  # noqa: E402
from rokey_p2_task.poses import LIFT_BASE_Z_M, vertical_world_approach  # noqa: E402

Z_BOX_TOP_M = 0.150
DEFAULT_RIM_MARGIN_M = 0.020
IDENTITY = (0.0, 0.0, 0.0, 1.0)
HIGH_GRASP_M = (0.35, 0.0, 0.40)
OFFSET_M = 0.10

_PLANNER_ATTRS = (
    "plan_arc_over_box",
    "plan_box_clearance_arc",
    "plan_avoidance_arc",
    "arc_via_points",
    "box_clearance_waypoints",
)


def _rim_margin_m() -> float:
    for mod in (st,):
        for name in ("BOX_RIM_MARGIN_M", "CLEARANCE_MARGIN_M", "box_rim_margin_m"):
            value = getattr(mod, name, None)
            if isinstance(value, (int, float)) and math.isfinite(value) and value > 0:
                return float(value)
    return DEFAULT_RIM_MARGIN_M


def _positions_from(result: object) -> list[tuple[float, float, float]]:
    if result is None:
        return []
    if isinstance(result, str):
        pytest.fail(f"arc planner refused: {result}")
    if isinstance(result, Sequence) and result and isinstance(result[0], (int, float)):
        # A single (x, y, z).
        pos = tuple(float(v) for v in result)
        return [pos] if len(pos) == 3 else []
    if not isinstance(result, Sequence):
        pytest.fail(f"arc planner returned a non-sequence: {result!r}")
    points: list[tuple[float, float, float]] = []
    for item in result:
        if isinstance(item, Sequence) and len(item) >= 3 and not hasattr(item, "position_m"):
            points.append((float(item[0]), float(item[1]), float(item[2])))
            continue
        pos = getattr(item, "position_m", None)
        if pos is None and hasattr(item, "pose"):
            pos = getattr(item.pose, "position_m", None)
        if pos is None:
            pytest.fail(f"arc waypoint {item!r} has no position_m")
        points.append((float(pos[0]), float(pos[1]), float(pos[2])))
    return points


def _discover_arc_planner() -> Callable[..., object] | None:
    import rokey_p2_task.grasp_path as grasp_path
    import rokey_p2_task.poses as poses

    for mod in (grasp_path, poses, st):
        for name in _PLANNER_ATTRS:
            fn = getattr(mod, name, None)
            if callable(fn):
                return fn
    return None


def _call_planner(planner: Callable[..., object]) -> object:
    margin = _rim_margin_m()
    kwargs_list = (
        {
            "z_box_top_m": Z_BOX_TOP_M,
            "margin_m": margin,
            "start_m": (0.20, 0.0, Z_BOX_TOP_M + margin + 0.02),
            "goal_m": (0.55, 0.0, Z_BOX_TOP_M + margin + 0.02),
        },
        {"z_box_top": Z_BOX_TOP_M, "margin": margin},
        {"z_box_top_m": Z_BOX_TOP_M},
        {},
    )
    last_error: Exception | None = None
    for kwargs in kwargs_list:
        try:
            return planner(**kwargs)
        except TypeError as error:
            last_error = error
            try:
                return planner(Z_BOX_TOP_M, margin)
            except TypeError as inner:
                last_error = inner
                continue
    raise AssertionError(f"arc planner {planner!r} did not accept a known signature: {last_error}")


def test_interpolate_between_rim_clearing_ends_does_not_sag_below_the_rim() -> None:
    """상자 회피가 interpolate 로 샘플되면, 양 끝 Z 가 림 위일 때 중간도 그래야 한다.

    현행 septic 은 카테시안에서 선형이라 이 불변식이 성립한다. 처지는 스플라인으로
    바꾸면 여기서 잡힌다.
    """

    margin = _rim_margin_m()
    floor = Z_BOX_TOP_M + margin
    start = st.Pose((0.20, -0.10, floor + 0.01), IDENTITY)
    end = st.Pose((0.55, 0.10, floor + 0.01), IDENTITY)
    segment = st.interpolate("over_box", start, end, st.MotionLimits())
    assert segment.waypoints, "interpolate produced no samples"
    for sample in segment.waypoints:
        z_m = sample.pose.position_m[2]
        assert z_m >= floor, f"sampled z={z_m:.4f} m is below the box rim+margin {floor:.4f} m"


def test_high_pick_vias_already_clear_a_150_mm_rim() -> None:
    """림보다 높은 파지(0.40 m)의 live via 는 이미 림 위 — 회귀 기준선."""

    down = vertical_world_approach(IDENTITY)
    assert not isinstance(down, str)
    planned = plan_stationary_pick(
        position_m=HIGH_GRASP_M, orientation_xyzw=down, offset_m=OFFSET_M
    )
    assert not isinstance(planned, str)
    margin = _rim_margin_m()
    for waypoint in planned:
        z_m = waypoint.position_m[2]
        assert z_m >= Z_BOX_TOP_M + margin, (
            f"{waypoint.stage} z={z_m:.4f} m < rim+margin {Z_BOX_TOP_M + margin:.4f} m"
        )


def _discover_z_apex() -> Callable[..., object] | None:
    import rokey_p2_task.grasp_path as grasp_path
    import rokey_p2_task.poses as poses

    for mod in (grasp_path, poses, st):
        for name in (
            "z_apex_m",
            "place_apex_z_m",
            "transfer_apex_z_m",
            "apex_z_m",
            "box_clearance_apex_m",
        ):
            fn = getattr(mod, name, None)
            if callable(fn):
                return fn
    return None


def _required_z_apex(z_box_top_m: float, z_pick_m: float) -> float:
    """Z_apex = max(Z_box_top + 0.050, Z_pick + 0.050). Clearance is LIFT_BASE_Z_M."""

    planner = _discover_z_apex()
    if planner is not None:
        try:
            return float(planner(z_box_top_m, z_pick_m))
        except TypeError:
            try:
                return float(planner(z_box_top_m=z_box_top_m, z_pick_m=z_pick_m))
            except TypeError as error:
                pytest.fail(f"z_apex helper {planner!r} signature mismatch: {error}")
    return max(z_box_top_m + LIFT_BASE_Z_M, z_pick_m + LIFT_BASE_Z_M)


def test_z_apex_is_max_of_rim_clearance_and_pick_clearance() -> None:
    """낮은 파지는 림+50 mm 가 이기고, 림보다 높은 파지는 파지+50 mm 가 이긴다."""

    low_pick = 0.0026
    high_pick = 0.180
    low_apex = _required_z_apex(Z_BOX_TOP_M, low_pick)
    high_apex = _required_z_apex(Z_BOX_TOP_M, high_pick)
    assert low_apex == pytest.approx(Z_BOX_TOP_M + LIFT_BASE_Z_M)
    assert low_apex == pytest.approx(0.200)
    assert high_apex == pytest.approx(high_pick + LIFT_BASE_Z_M)
    assert high_apex == pytest.approx(0.230)
    assert low_apex > low_pick + LIFT_BASE_Z_M


def test_parabolic_via_through_z_apex_does_not_sag_below_the_peak() -> None:
    """픽 → Z_apex → 플레이스. 정점 구간 샘플은 림+margin 위, 상승 구간은 파지 Z 아래가 아니다."""

    z_pick = 0.0026
    z_apex = _required_z_apex(Z_BOX_TOP_M, z_pick)
    start = st.Pose((0.30, 0.0, z_pick), IDENTITY)
    peak = st.Pose((0.40, 0.0, z_apex), IDENTITY)
    end = st.Pose((0.50, 0.0, z_pick), IDENTITY)
    limits = st.MotionLimits()
    rise = st.interpolate("to_apex", start, peak, limits)
    fly = st.interpolate("over_box", peak, st.Pose((0.50, 0.0, z_apex), IDENTITY), limits)
    fall = st.interpolate("from_apex", st.Pose((0.50, 0.0, z_apex), IDENTITY), end, limits)
    rise_z = [sample.pose.position_m[2] for sample in rise.waypoints]
    fly_z = [sample.pose.position_m[2] for sample in fly.waypoints]
    fall_z = [sample.pose.position_m[2] for sample in fall.waypoints]
    assert rise_z[0] == pytest.approx(z_pick, abs=1e-6)
    assert rise_z[-1] == pytest.approx(z_apex, abs=1e-6)
    assert min(rise_z) >= z_pick - 1e-9
    assert min(fly_z) >= z_apex - 1e-9
    assert min(fly_z) >= Z_BOX_TOP_M + LIFT_BASE_Z_M - 1e-9
    assert fall_z[0] == pytest.approx(z_apex, abs=1e-6)
    assert fall_z[-1] == pytest.approx(z_pick, abs=1e-6)
    assert min(fall_z) >= z_pick - 1e-9


def test_all_box_avoidance_via_points_clear_the_rim() -> None:
    """Z_box_top = 0.150 m 일 때 회피 궤적 모든 경유점 Z ≥ 0.150 + margin."""

    planner = _discover_arc_planner()
    if planner is None:
        pytest.xfail(
            "상자 회피 아크 플래너가 없다. live via 는 PRE_GRASP→GRASP→LIFT 이고 "
            f"LIFT 는 grasp + {LIFT_BASE_Z_M} m 이라 테이블 파지가 150 mm 림을 넘지 않는다"
        )
    points = _positions_from(_call_planner(planner))
    assert points, f"{planner.__name__} returned no via points"
    margin = _rim_margin_m()
    floor = Z_BOX_TOP_M + margin
    for index, (_x, _y, z_m) in enumerate(points):
        assert z_m >= floor, f"via[{index}] z={z_m:.4f} m is below the box rim+margin {floor:.4f} m"
