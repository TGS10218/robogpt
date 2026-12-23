"""합성 occupancy 직경(180°) 파지. bag 은 호출하지 않는다.

``scripts/grasp_antipodal_from_bag.py``. ``geometry.py`` 는 안 고친다.
"""

from __future__ import annotations

import ast
import importlib.util
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_script():
    path = ROOT / "scripts" / "grasp_antipodal_from_bag.py"
    spec = importlib.util.spec_from_file_location("rokey_grasp_antipodal_from_bag", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


ANTI = load_script()
VOXEL = 0.005
MAX_AP = 0.11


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


def test_does_not_import_ros_or_numpy_at_module_level() -> None:
    source = (ROOT / "scripts" / "grasp_antipodal_from_bag.py").read_text(encoding="utf-8")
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
        ANTI.parse_args(["--bag", "/tmp/missing", "--golden", "/tmp/g", "--out", "/tmp/o"])
    except SystemExit:
        return
    raise AssertionError("depth-scale must be required")


def test_bar_diameter_is_short_axis_not_length() -> None:
    grasps = ANTI.search_antipodal(_bar(), voxel_m=VOXEL, max_aperture_m=MAX_AP)
    assert grasps
    top = grasps[0]
    assert top.width_m < 0.045
    assert abs(math.sin(top.theta)) > 0.7
    xs = [c[0] for c in _bar()]
    x_mid = (min(xs) + max(xs)) * 0.5 * VOXEL
    span = (max(xs) - min(xs)) * VOXEL
    assert abs(top.center[0] - x_mid) < 0.35 * span


def test_bar_skips_unbalanced_end_caps() -> None:
    grasps = ANTI.search_antipodal(_bar(), voxel_m=VOXEL, max_aperture_m=MAX_AP)
    assert grasps
    assert grasps[0].balance >= ANTI.BALANCE_MIN


def test_hammer_prefers_handle_thickness() -> None:
    grasps = ANTI.search_antipodal(_hammer(), voxel_m=VOXEL, max_aperture_m=MAX_AP)
    assert grasps
    assert grasps[0].width_m < 0.05
    # Handle cells x<34; head centroid is ~0.215 m. Neck (~0.17 m) still counts.
    assert grasps[0].center[0] < 0.19


def test_why_does_not_span_both_handles() -> None:
    grasps = ANTI.search_antipodal(_why(), voxel_m=VOXEL, max_aperture_m=MAX_AP)
    assert grasps
    assert grasps[0].width_m < 0.04
