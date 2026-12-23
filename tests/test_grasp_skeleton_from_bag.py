"""합성 occupancy 뼈대. bag 은 호출하지 않는다.

``scripts/grasp_skeleton_from_bag.py`` 의 Zhang-Suen · spur 제거 · 분기점
분류만 본다. A1 재생은 마스터 PC 명령이다. ``geometry.py`` 는 안 고친다.
"""

from __future__ import annotations

import ast
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_script():
    path = ROOT / "scripts" / "grasp_skeleton_from_bag.py"
    spec = importlib.util.spec_from_file_location("rokey_grasp_skeleton_from_bag", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


SKEL = load_script()


def _rect(x0: int, y0: int, x1: int, y1: int) -> set[tuple[int, int]]:
    return {(x, y) for x in range(x0, x1) for y in range(y0, y1)}


def _bar() -> set[tuple[int, int]]:
    return _rect(0, 0, 30, 6)


def _tee() -> set[tuple[int, int]]:
    cross = _rect(0, 0, 21, 5)
    stem = _rect(8, 5, 13, 26)
    return cross | stem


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


def _hammer() -> set[tuple[int, int]]:
    """손잡이 + 두꺼운 머리. 세선화만 하면 머리가 + 가 되기 쉽다."""

    handle = _rect(0, 10, 40, 16)
    head = _rect(34, 0, 52, 26)
    return handle | head


def _bar_with_thin_hole() -> set[tuple[int, int]]:
    bar = _rect(0, 0, 40, 8)
    hole = _rect(12, 3, 28, 5)
    return bar - hole


def test_does_not_import_ros_or_numpy_at_module_level() -> None:
    source = (ROOT / "scripts" / "grasp_skeleton_from_bag.py").read_text(encoding="utf-8")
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
        SKEL.parse_args(["--bag", "/tmp/missing", "--golden", "/tmp/g", "--out", "/tmp/o"])
    except SystemExit:
        return
    raise AssertionError("depth-scale must be required")


def test_bar_has_two_ends_no_junction() -> None:
    result = SKEL.skeletonize(_bar())
    assert SKEL.components(result.skeleton) == 1
    assert len(result.junctions) == 0
    assert len(result.endpoints) == 2
    xs = {cell[0] for cell in result.skeleton}
    ys = {cell[1] for cell in result.skeleton}
    assert max(xs) - min(xs) >= 20
    assert max(ys) - min(ys) <= 2


def test_tee_has_a_junction() -> None:
    result = SKEL.skeletonize(_tee())
    assert SKEL.components(result.skeleton) == 1
    assert len(result.junctions) >= 1
    assert len(result.endpoints) >= 3


def test_why_has_a_junction() -> None:
    result = SKEL.skeletonize(_why())
    assert SKEL.components(result.skeleton) == 1
    assert len(result.junctions) >= 1
    assert len(result.endpoints) >= 3


def test_prunes_short_spur() -> None:
    bar = {(x, 0) for x in range(24)}
    spur = {(12, 1), (12, 2)}
    pruned = SKEL.prune_spurs(bar | spur, max_len=3)
    assert (12, 1) not in pruned
    assert (12, 2) not in pruned
    assert (0, 0) in pruned and (23, 0) in pruned
    ends, junctions = SKEL.classify(pruned)
    assert junctions == set()
    assert len(ends) == 2


def test_keeps_long_arm_of_tee() -> None:
    result = SKEL.skeletonize(_tee(), spur_cells=3)
    ys = {cell[1] for cell in result.skeleton}
    assert max(ys) - min(ys) >= 15


def test_chamfer_peaks_inside_disk() -> None:
    disk = {(x, y) for x in range(-6, 7) for y in range(-6, 7) if x * x + y * y <= 36}
    dt = SKEL.chamfer_dt(disk)
    center = dt[(0, 0)]
    rim = min(dt[(x, y)] for x, y in disk if x * x + y * y >= 25)
    assert center > rim


def test_feature_transform_matches_dt_and_points_outside() -> None:
    disk = {(x, y) for x in range(-6, 7) for y in range(-6, 7) if x * x + y * y <= 36}
    dt, feature = SKEL.chamfer_feature_transform(disk)
    assert dt == SKEL.chamfer_dt(disk)
    site = feature[(0, 0)]
    assert site not in disk
    assert abs(site[0]) >= 6 or abs(site[1]) >= 6


def test_hammer_head_is_tee_not_plus() -> None:
    result = SKEL.skeletonize(_hammer())
    assert SKEL.components(result.skeleton) == 1
    assert len(result.endpoints) == 3
    assert len(result.junctions) >= 1
    assert min(cell[0] for cell in result.endpoints) <= 8


def test_morph_close_1_fills_unit_hole_not_open_bay() -> None:
    bar = _rect(0, 0, 12, 5)
    hole = {(5, 2)}
    closed = SKEL.morph_close_1(bar - hole)
    assert (5, 2) in closed
    bay = bar - {(11, 2)}
    closed_bay = SKEL.morph_close_1(bay)
    assert (11, 2) not in closed_bay


def test_thin_loop_collapses_to_one_line() -> None:
    result = SKEL.skeletonize(_bar_with_thin_hole())
    assert SKEL.components(result.skeleton) == 1
    assert len(result.junctions) == 0
    assert len(result.endpoints) == 2
    ys = {cell[1] for cell in result.skeleton}
    assert max(ys) - min(ys) <= 3
