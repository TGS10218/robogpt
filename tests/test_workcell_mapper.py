"""Class-agnostic table strip + DBSCAN. No camera, bag, or YOLO.

Two synthetic cubes on a plane. Numpy-free nested tuples so CI matches
``tests/test_grasp_geometry.py``.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
VISION_PKG = ROOT / "ros2" / "rokey_p2_vision"
MAPPING_PATH = VISION_PKG / "rokey_p2_vision" / "mapping" / "workcell_mapper.py"
NODE_PATH = VISION_PKG / "rokey_p2_vision" / "detection_node.py"
FORBIDDEN_IMPORTS = frozenset(
    {
        "rclpy",
        "sensor_msgs",
        "ultralytics",
        "numpy",
        "cv2",
        "tf2",
        "tf2_ros",
        "tf2_geometry_msgs",
        "sklearn",
    }
)

if str(VISION_PKG) not in sys.path:
    sys.path.insert(0, str(VISION_PKG))

for _stub in [
    name for name in sys.modules if name == "rokey_p2_vision" or name.startswith("rokey_p2_vision.")
]:
    del sys.modules[_stub]

from rokey_p2_vision.grasp import table_remove  # noqa: E402
from rokey_p2_vision.mapping.workcell_mapper import (  # noqa: E402
    CLUSTER_EPS_M,
    GEOMETRY_LABEL_PREFIX,
    ScanView,
    blobs_to_detection_fields,
    discover_objects,
    geometry_detection_fields,
    integrate_views,
)

FX = FY = 400.0
CX = 80.0
CY = 60.0
WIDTH = 160
HEIGHT = 120
TABLE_Z = 0.500


def _grid(x0: float, x1: float, y0: float, y1: float, z0: float, z1: float, step: float) -> list:
    points = []
    x = x0
    while x <= x1 + 1e-12:
        y = y0
        while y <= y1 + 1e-12:
            z = z0
            while z <= z1 + 1e-12:
                points.append((x, y, z))
                z += step
            y += step
        x += step
    return points


def _table_and_two_cubes() -> list:
    table = _grid(-0.20, 0.20, -0.15, 0.15, TABLE_Z, TABLE_Z, 0.010)
    cube_a = _grid(-0.10, -0.06, -0.02, 0.02, 0.430, 0.480, 0.005)
    cube_b = _grid(0.06, 0.10, -0.02, 0.02, 0.430, 0.480, 0.005)
    return table + cube_a + cube_b


def test_mapping_module_does_not_import_ros_tf_or_numpy() -> None:
    tree = ast.parse(MAPPING_PATH.read_text(encoding="utf-8"), filename=str(MAPPING_PATH))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module.split(".")[0])
    assert roots.isdisjoint(FORBIDDEN_IMPORTS)
    source = MAPPING_PATH.read_text(encoding="utf-8")
    assert "PointCloud2" not in source
    assert "tf2" not in source


def test_two_raised_cubes_become_geometry_objects() -> None:
    blobs, plane = discover_objects(
        _table_and_two_cubes(),
        fx=FX,
        fy=FY,
        cx=CX,
        cy=CY,
        image_width=WIDTH,
        image_height=HEIGHT,
    )
    assert plane is not None
    assert len(blobs) == 2
    fields = blobs_to_detection_fields(blobs, stamp_sec=17, stamp_nanosec=5)
    assert [item["label"] for item in fields] == [
        f"{GEOMETRY_LABEL_PREFIX}1",
        f"{GEOMETRY_LABEL_PREFIX}2",
    ]
    for item in fields:
        assert item["confidence"] == 1.0
        assert item["has_position"] is True
        assert item["has_support_surface"] is True
        contact = item["support_surface_point"]
        assert contact is not None
        assert contact[2] == pytest.approx(TABLE_Z, abs=0.015)
        assert str(item["detection_id"]).startswith("17.000000005:")


def test_an_object_wider_than_rg2_is_dropped() -> None:
    table = _grid(-0.25, 0.25, -0.20, 0.20, TABLE_Z, TABLE_Z, 0.010)
    wide = _grid(-0.08, 0.08, -0.08, 0.08, 0.430, 0.480, 0.008)
    blobs, _plane = discover_objects(
        table + wide,
        fx=FX,
        fy=FY,
        cx=CX,
        cy=CY,
        image_width=WIDTH,
        image_height=HEIGHT,
    )
    assert blobs == []


def test_integrate_views_applies_the_caller_matrix_and_voxels() -> None:
    cube = tuple(_grid(-0.02, 0.02, -0.02, 0.02, 0.40, 0.44, 0.005))
    shift = (
        (1.0, 0.0, 0.0, 0.10),
        (0.0, 1.0, 0.0, 0.0),
        (0.0, 0.0, 1.0, 0.0),
    )
    merged = integrate_views(
        [ScanView(points=cube), ScanView(points=cube, cam_to_map=shift)],
        voxel_m=0.005,
    )
    xs = [point[0] for point in merged]
    assert min(xs) < 0.0
    assert max(xs) > 0.08


def test_geometry_fields_from_depth_use_the_stamp_id_contract() -> None:
    depth = [[500] * WIDTH for _ in range(HEIGHT)]
    for row in range(30, 80):
        for col in range(15, 45):
            depth[row][col] = 430
    for row in range(30, 80):
        for col in range(110, 145):
            depth[row][col] = 430
    fields = geometry_detection_fields(
        depth,
        depth_scale=0.001,
        fx=FX,
        fy=FY,
        cx=CX,
        cy=CY,
        image_width=WIDTH,
        image_height=HEIGHT,
        stamp_sec=3,
        stamp_nanosec=7,
    )
    assert fields
    assert all(item["label"].startswith(GEOMETRY_LABEL_PREFIX) for item in fields)
    assert all(item["detection_id"].startswith("3.000000007:") for item in fields)


def test_cluster_eps_is_fifteen_millimetres() -> None:
    assert CLUSTER_EPS_M == pytest.approx(0.015)


def test_support_floor_is_seat_floor_not_a_new_constant() -> None:
    source = MAPPING_PATH.read_text(encoding="utf-8")
    assert "SEAT_FLOOR_M" in source
    assert "0.0026" not in source
    assert table_remove.SEAT_FLOOR_M == pytest.approx(0.005)


def test_the_node_appends_geometry_blobs_without_tf() -> None:
    source = NODE_PATH.read_text(encoding="utf-8")
    assert "geometry_detection_fields" in source
    assert "tf2" not in source
    tree = ast.parse(source, filename=str(NODE_PATH))
    on_image = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "_on_image"
    )
    names = []
    for child in ast.walk(on_image):
        if isinstance(child, ast.Call):
            if isinstance(child.func, ast.Name):
                names.append(child.func.id)
            elif isinstance(child.func, ast.Attribute):
                names.append(child.func.attr)
    assert "geometry_detection_fields" in names
    assert "map_detections" in names
