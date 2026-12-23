"""합성 occupancy 비대칭(손잡이 끝+δ) 파지. bag 은 호출하지 않는다.

``scripts/grasp_asymmetric_from_bag.py``. antipodal 검색을 재사용하고
``geometry.py`` 는 안 고친다.
"""

from __future__ import annotations

import ast
import importlib.util
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_script():
    path = ROOT / "scripts" / "grasp_asymmetric_from_bag.py"
    spec = importlib.util.spec_from_file_location("rokey_grasp_asymmetric_from_bag", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


ASYM = load_script()
VOXEL = 0.005
MAX_AP = 0.11
INSET = 0.0114
JUMP = 0.010
FLOOR = 0.0125


def _rect(x0: int, y0: int, x1: int, y1: int) -> set[tuple[int, int]]:
    return {(x, y) for x in range(x0, x1) for y in range(y0, y1)}


def _bar() -> set[tuple[int, int]]:
    return _rect(0, 0, 30, 6)


def _hammer() -> set[tuple[int, int]]:
    handle = _rect(0, 10, 40, 16)
    head = _rect(34, 0, 52, 26)
    return handle | head


def _why() -> set[tuple[int, int]]:
    cells: set[tuple[int, int]] = set()
    for t in range(12):
        lx = t
        ly = t
        rx = 22 - t
        ry = t
        for dx in range(-1, 2):
            for dy in range(-1, 2):
                cells.add((lx + dx, ly + dy))
                cells.add((rx + dx, ry + dy))
    cells |= _rect(10, 11, 13, 28)
    return cells


def _screwdriver() -> set[tuple[int, int]]:
    handle = _rect(0, 3, 18, 10)
    shaft = _rect(18, 5, 42, 8)
    return handle | shaft


def _search(occupied, *, fat_handle=False, dt_jump_m=JUMP, handle_inset_m=INSET):
    return ASYM.search_asymmetric(
        occupied,
        voxel_m=VOXEL,
        max_aperture_m=MAX_AP,
        dt_jump_m=dt_jump_m,
        handle_inset_m=handle_inset_m,
        grip_floor_m=FLOOR,
        fat_handle=fat_handle,
    )


def test_does_not_import_ros_or_numpy_at_module_level() -> None:
    source = (ROOT / "scripts" / "grasp_asymmetric_from_bag.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    forbidden = {"rclpy", "rosbag2_py", "sensor_msgs", "numpy", "cv2", "cv_bridge", "scipy"}
    for node in tree.body:
        names: set[str] = set()
        if isinstance(node, ast.Import):
            names = {alias.name.split(".", 1)[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names = {node.module.split(".", 1)[0]}
        assert names.isdisjoint(forbidden)


def test_parse_args_requires_depth_scale() -> None:
    try:
        ASYM.parse_args(["--bag", "/tmp/missing", "--golden", "/tmp/g", "--out", "/tmp/o"])
    except SystemExit:
        return
    raise AssertionError("depth-scale must be required")


def test_bar_stays_symmetric_and_near_mid() -> None:
    policy, grasps = _search(_bar())
    assert policy.kind == "symmetric"
    assert grasps
    top = grasps[0]
    assert top.width_m < 0.045
    xs = [c[0] for c in _bar()]
    x_mid = (min(xs) + max(xs)) * 0.5 * VOXEL
    span = (max(xs) - min(xs)) * VOXEL
    assert abs(top.center[0] - x_mid) < 0.35 * span


def test_hammer_stations_on_handle_not_head() -> None:
    policy, grasps = _search(_hammer())
    assert policy.kind.startswith("asymm")
    assert grasps
    assert FLOOR <= grasps[0].width_m < 0.05
    assert grasps[0].center[0] < 0.17
    if policy.station is not None:
        assert policy.station[0] < 34


def test_hammer_ignores_thin_spur_below_grip_floor() -> None:
    occupied = _hammer() | {(40, 16), (41, 16), (42, 16)}
    policy, grasps = _search(occupied)
    assert grasps
    assert grasps[0].width_m >= FLOOR
    assert grasps[0].center[0] < 0.17


def test_why_stays_on_one_handle() -> None:
    policy, grasps = _search(_why())
    assert policy.kind.startswith("asymm")
    assert grasps
    assert grasps[0].width_m < 0.04


def test_screwdriver_fat_handle_not_shaft() -> None:
    policy, grasps = _search(_screwdriver(), fat_handle=True)
    assert policy.kind.startswith("asymm")
    assert grasps
    assert grasps[0].width_m >= FLOOR
    assert grasps[0].center[0] < 0.09
    if policy.station is not None:
        assert policy.station[0] < 18


def test_dt_jump_threshold_keeps_flat_bar_symmetric() -> None:
    policy, _grasps = _search(_bar(), dt_jump_m=0.006)
    assert policy.kind == "symmetric"


def _dumbbell() -> set[tuple[int, int]]:
    left = _rect(0, 0, 10, 10)
    bar = _rect(10, 3, 30, 7)
    right = _rect(30, 0, 40, 10)
    return left | bar | right


def test_centered_thick_ends_stay_symmetric() -> None:
    policy, grasps = _search(_dumbbell())
    assert policy.kind == "symmetric"
    assert grasps
    xs = [c[0] for c in _dumbbell()]
    x_mid = (min(xs) + max(xs)) * 0.5 * VOXEL
    span = (max(xs) - min(xs)) * VOXEL
    assert abs(grasps[0].center[0] - x_mid) < 0.35 * span


def test_larger_inset_moves_station_inward() -> None:
    close = _search(_hammer(), handle_inset_m=0.0114)[0]
    mid = _search(_hammer(), handle_inset_m=0.0228)[0]
    far = _search(_hammer(), handle_inset_m=0.050)[0]
    assert close.station is not None and mid.station is not None and far.station is not None
    assert close.distal is not None
    d0 = math.hypot(close.station[0] - close.distal[0], close.station[1] - close.distal[1])
    d1 = math.hypot(mid.station[0] - mid.distal[0], mid.station[1] - mid.distal[1])
    d2 = math.hypot(far.station[0] - far.distal[0], far.station[1] - far.distal[1])
    assert d1 >= d0
    assert d2 >= d1


def test_palm_center_inset_is_about_40mm() -> None:
    policy, grasps = _search(_hammer(), handle_inset_m=ASYM.DEFAULT_HANDLE_INSET_M)
    assert abs(ASYM.DEFAULT_HANDLE_INSET_M - 0.040) < 1e-12
    assert policy.station is not None and policy.distal is not None
    assert grasps
    dist_m = (
        math.hypot(
            policy.station[0] - policy.distal[0],
            policy.station[1] - policy.distal[1],
        )
        * VOXEL
    )
    assert 0.035 <= dist_m <= 0.045
    assert policy.station[0] < 34
    assert grasps[0].center[0] < 0.17


def _along(grasps, policy) -> float:
    tan = ASYM._handle_tangent(policy.handle)
    return ASYM._along_handle(grasps[0].theta, tan)


def _stair_handle() -> set[tuple[int, int]]:
    """Horizontal bar with a 1-cell step every 8 columns — bag-like stairs."""

    cells: set[tuple[int, int]] = set()
    for x in range(40):
        y0 = x // 8
        for y in range(y0, y0 + 6):
            cells.add((x, y))
    return cells


def test_inscribed_bar_diameter_is_perpendicular() -> None:
    policy, grasps = ASYM.search_asymmetric(
        _bar(),
        voxel_m=VOXEL,
        max_aperture_m=MAX_AP,
        dt_jump_m=JUMP,
        handle_inset_m=INSET,
        grip_floor_m=FLOOR,
        contact=ASYM.CONTACT_INSCRIBED,
    )
    assert policy.kind == "symmetric"
    assert grasps
    assert _along(grasps, policy) <= 0.15
    assert grasps[0].width_m < 0.045


def test_inscribed_stair_handle_not_worse_than_antipodal() -> None:
    occupied = _stair_handle()
    kwargs = dict(
        voxel_m=VOXEL,
        max_aperture_m=MAX_AP,
        dt_jump_m=JUMP,
        handle_inset_m=0.0228,
        grip_floor_m=FLOOR,
    )
    pol_a, g_a = ASYM.search_asymmetric(occupied, contact=ASYM.CONTACT_ANTIPODAL, **kwargs)
    pol_i, g_i = ASYM.search_asymmetric(occupied, contact=ASYM.CONTACT_INSCRIBED, **kwargs)
    assert g_i
    assert _along(g_i, pol_i) <= 0.25
    if g_a:
        assert _along(g_i, pol_i) <= _along(g_a, pol_a) + 1e-9


def test_segment_bar_stays_perpendicular() -> None:
    policy, grasps = ASYM.search_asymmetric(
        _bar(),
        voxel_m=VOXEL,
        max_aperture_m=MAX_AP,
        dt_jump_m=JUMP,
        handle_inset_m=INSET,
        grip_floor_m=FLOOR,
        contact=ASYM.CONTACT_SEGMENT,
        rdp_m=0.010,
    )
    assert grasps
    assert _along(grasps, policy) <= 0.15
    deg = math.degrees(grasps[0].theta) % 90.0
    assert min(deg, 90.0 - deg) <= 2.0


def test_segment_stair_normal_is_not_axis_aligned() -> None:
    occupied = _stair_handle()
    policy, grasps = ASYM.search_asymmetric(
        occupied,
        voxel_m=VOXEL,
        max_aperture_m=MAX_AP,
        dt_jump_m=JUMP,
        handle_inset_m=0.0228,
        grip_floor_m=FLOOR,
        contact=ASYM.CONTACT_SEGMENT,
        rdp_m=0.010,
    )
    assert grasps
    deg = math.degrees(grasps[0].theta) % 180.0
    off_axis = min(deg % 90.0, 90.0 - (deg % 90.0))
    assert off_axis >= 3.0
    assert _along(grasps, policy) <= 0.25
    loop = ASYM.simplified_boundary_m(occupied, voxel_m=VOXEL, rdp_m=0.010)
    assert 3 <= len(loop) <= 8
