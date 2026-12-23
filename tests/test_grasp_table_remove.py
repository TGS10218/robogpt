"""Shared table-strip before ``propose_grasps``. Not grasp geometry.

``geometry.py`` stays ROI-only. This file guards the pre-process that the bag
harness and ``GetGraspCandidates`` both import: full-frame planes, seed/keep
in the bbox, original depth when no overlapping support. Numpy-free nested
lists so CI matches ``tests/test_grasp_geometry.py``.
"""

from __future__ import annotations

import ast
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
VISION_PKG = ROOT / "ros2" / "rokey_p2_vision"
TABLE_PATH = VISION_PKG / "rokey_p2_vision" / "grasp" / "table_remove.py"
FORBIDDEN_IMPORTS = frozenset(
    {"rclpy", "sensor_msgs", "ultralytics", "numpy", "cv2", "tf2", "tf2_ros", "tf2_geometry_msgs"}
)

if str(VISION_PKG) not in sys.path:
    sys.path.insert(0, str(VISION_PKG))

for _stub in [
    name for name in sys.modules if name == "rokey_p2_vision" or name.startswith("rokey_p2_vision.")
]:
    del sys.modules[_stub]

from rokey_p2_vision import grasp_service  # noqa: E402
from rokey_p2_vision.grasp import table_remove  # noqa: E402

WIDTH = 80
HEIGHT = 80
FX = FY = 200.0
CX = CY = 40.0
DEPTH_SCALE = 0.001


def _blank() -> list[list[int]]:
    return [[0] * WIDTH for _ in range(HEIGHT)]


def _intrinsics_kwargs() -> dict[str, float | int]:
    return {
        "depth_scale": DEPTH_SCALE,
        "fx": FX,
        "fy": FY,
        "cx": CX,
        "cy": CY,
        "image_width": WIDTH,
        "image_height": HEIGHT,
    }


def test_the_module_does_not_import_ros_or_numpy() -> None:
    tree = ast.parse(TABLE_PATH.read_text(encoding="utf-8"), filename=str(TABLE_PATH))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module.split(".")[0])
    assert roots.isdisjoint(FORBIDDEN_IMPORTS)


def test_it_does_not_import_or_call_propose_grasps() -> None:
    tree = ast.parse(TABLE_PATH.read_text(encoding="utf-8"), filename=str(TABLE_PATH))
    imported: set[str] = set()
    called: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                called.add(node.func.id)
            elif isinstance(node.func, ast.Attribute):
                called.add(node.func.attr)
    assert "propose_grasps" not in imported
    assert "propose_grasps" not in called


def test_empty_planes_leave_the_original_depth() -> None:
    depth = _blank()
    depth[40][40] = 400
    before = [row[:] for row in depth]
    box = {"x": 0.4, "y": 0.4, "width": 0.2, "height": 0.2}
    removal = table_remove.apply_table_removal(depth, box, planes=[], **_intrinsics_kwargs())
    assert removal.support is None
    assert removal.removed == 0
    assert depth == before
    assert removal.depth == before


def test_table_strip_copies_only_roi_rows() -> None:
    depth = [[400] * WIDTH for _ in range(HEIGHT)]
    outside = depth[2]
    box = {"x": 0.4, "y": 0.4, "width": 0.2, "height": 0.2}
    plane = table_remove.SupportPlane(
        normal=(0.0, 0.0, -1.0),
        origin=(0.0, 0.0, 0.400),
        inliers=((0.0, 0.0, 0.400),),
    )
    cleaned, removed = table_remove.subtract_support_from_roi(
        depth,
        box,
        support=plane,
        **_intrinsics_kwargs(),
    )
    assert removed >= 0
    assert cleaned[2] is outside
    assert depth[2] is outside
    left, top, right, bottom = table_remove.roi_pixel_rect(
        box, image_width=WIDTH, image_height=HEIGHT
    )
    assert cleaned[top] is not depth[top]
    assert depth[top][left] == 400


def test_unproject_skips_non_finite_samples() -> None:
    depth = _blank()
    depth[40][40] = 400
    mixed: list[list[object]] = [list(row) for row in depth]
    mixed[40][41] = float("nan")
    mixed[40][42] = "nope"
    points = table_remove._unproject_frame(
        mixed,  # type: ignore[arg-type]
        depth_scale=DEPTH_SCALE,
        fx=FX,
        fy=FY,
        cx=CX,
        cy=CY,
    )
    assert len(points) == 1
    assert points[0][2] == pytest.approx(0.4)


def test_roi_pixel_rect_reads_detection_attributes_like_the_msg() -> None:
    mapping = {"x": 0.1, "y": 0.2, "width": 0.3, "height": 0.4}
    msg = SimpleNamespace(**mapping)
    assert table_remove.roi_pixel_rect(
        mapping, image_width=WIDTH, image_height=HEIGHT
    ) == table_remove.roi_pixel_rect(msg, image_width=WIDTH, image_height=HEIGHT)


def test_trial_tau_and_keep_are_the_a1_millimetres() -> None:
    assert table_remove.TABLE_TAU_M == pytest.approx(0.005)
    assert table_remove.TABLE_KEEP_M == pytest.approx(0.002)


def test_a_nearer_crowded_plane_loses_to_the_farther_table() -> None:
    """Inlier count is not the table. Optical z is."""

    box = {"x": 0.25, "y": 0.25, "width": 0.50, "height": 0.50}
    lid_z = 0.400
    table_z = 0.500
    nearer = table_remove.SupportPlane(
        normal=(0.0, 0.0, -1.0),
        origin=(0.0, 0.0, lid_z),
        inliers=tuple((0.0, 0.0, lid_z) for _ in range(80)),
    )
    table = table_remove.SupportPlane(
        normal=(0.0, 0.0, -1.0),
        origin=(0.0, 0.0, table_z),
        inliers=tuple((0.0, 0.0, table_z) for _ in range(20)),
    )
    chosen = table_remove.pick_support_plane(
        [nearer, table],
        box,
        fx=FX,
        fy=FY,
        cx=CX,
        cy=CY,
        image_width=WIDTH,
        image_height=HEIGHT,
    )
    assert chosen is table


def test_synthetic_table_is_masked_before_a_grasp_candidate_is_filled() -> None:
    """Offline depth -> RANSAC strip -> GraspCandidate-shaped reply."""

    depth = [[400] * WIDTH for _ in range(HEIGHT)]
    for row in range(32, 48):
        for column in range(20, 60):
            depth[row][column] = 360
    detected = SimpleNamespace(
        detection_id="synthetic:0",
        label="hammer",
        x=0.15,
        y=0.30,
        width=0.70,
        height=0.40,
    )

    removal = table_remove.apply_table_removal(
        depth,
        detected,
        **_intrinsics_kwargs(),
    )

    assert removal.support is not None
    assert removal.depth[25][15] == 0
    assert removal.depth[40][40] == 360
    assert depth[25][15] == 400
    assert depth[40][40] == 360

    region = grasp_service.region_for(
        detected,
        depth=removal.depth,
        intrinsics={
            "fx": FX,
            "fy": FY,
            "cx": CX,
            "cy": CY,
            "width": WIDTH,
            "height": HEIGHT,
        },
        depth_scale=DEPTH_SCALE,
    )
    planned = grasp_service.plan(region, max_candidates=1)
    assert planned.candidates

    position = SimpleNamespace(x=0.0, y=0.0, z=0.0)
    orientation = SimpleNamespace(x=0.0, y=0.0, z=0.0, w=1.0)
    message = SimpleNamespace(
        header=None,
        detection_id="",
        label="",
        pose=SimpleNamespace(position=position, orientation=orientation),
        width=0.0,
        quality=0.0,
        strategy="",
        semantic_part="",
        has_support_surface=False,
        support_surface_point=SimpleNamespace(x=0.0, y=0.0, z=0.0),
    )
    header = SimpleNamespace(frame_id="camera_color_optical_frame")
    filled = grasp_service.fill_candidate(
        message,
        planned.candidates[0],
        header=header,
        detection=detected,
    )

    assert filled.header is header
    assert (filled.detection_id, filled.label) == ("synthetic:0", "hammer")
    assert filled.strategy == grasp_service.STRATEGY_V1
    assert 0.0 < filled.width <= 0.11
    assert 0.0 < filled.quality <= 1.0
    quaternion = filled.pose.orientation
    assert (quaternion.x**2 + quaternion.y**2 + quaternion.z**2 + quaternion.w**2) == pytest.approx(
        1.0
    )
    assert filled.has_support_surface is False
    assert (
        filled.support_surface_point.x,
        filled.support_surface_point.y,
        filled.support_surface_point.z,
    ) == (
        0.0,
        0.0,
        0.0,
    )


def test_horizontal_projection_keeps_xy_and_lands_on_the_plane() -> None:
    plane = table_remove.SupportPlane(normal=(0.0, 0.0, -1.0), origin=(0.0, 0.0, 0.500), inliers=())
    contact = table_remove.project_point_onto_support((0.04, -0.02, 0.400), plane)
    assert contact[0] == pytest.approx(0.04)
    assert contact[1] == pytest.approx(-0.02)
    assert contact[2] == pytest.approx(0.500)


def test_tilted_projection_moves_xy_not_only_z() -> None:
    nx, nz = 0.2, -1.0
    length = math.sqrt(nx * nx + nz * nz)
    normal = (nx / length, 0.0, nz / length)
    origin = (0.0, 0.0, 0.500)
    plane = table_remove.SupportPlane(normal=normal, origin=origin, inliers=())
    point = (0.05, 0.01, 0.400)
    contact = table_remove.project_point_onto_support(point, plane)
    assert contact[0] != pytest.approx(point[0])
    assert table_remove._plane_dist(contact, normal, origin) == pytest.approx(0.0, abs=1e-12)


def test_a_point_through_the_table_is_dropped() -> None:
    plane = table_remove.SupportPlane(normal=(0.0, 0.0, -1.0), origin=(0.0, 0.0, 0.500), inliers=())
    through = (0.0, 0.0, 0.500 + table_remove.SEAT_FLOOR_M + 0.001)
    assert table_remove.punches_through_support(through, plane)
    assert not table_remove.punches_through_support((0.0, 0.0, 0.400), plane)
    barely = (0.0, 0.0, 0.500 + table_remove.SEAT_FLOOR_M * 0.5)
    assert not table_remove.punches_through_support(barely, plane)


def test_a_flipped_normal_still_treats_farther_z_as_through() -> None:
    plane = table_remove.SupportPlane(normal=(0.0, 0.0, 1.0), origin=(0.0, 0.0, 0.500), inliers=())
    assert table_remove.punches_through_support((0.0, 0.0, 0.520), plane)
    assert not table_remove.punches_through_support((0.0, 0.0, 0.400), plane)


def test_punch_through_reuses_seat_floor_not_a_new_constant() -> None:
    source = TABLE_PATH.read_text(encoding="utf-8")
    assert "floor_m: float = SEAT_FLOOR_M" in source
    assert "PUNCH" not in source
    assert "THROUGH_M" not in source


def test_the_vision_package_does_not_import_tf2() -> None:
    forbidden = {"tf2", "tf2_ros", "tf2_geometry_msgs"}
    for path in VISION_PKG.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        roots: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                roots.add(node.module.split(".")[0])
        assert roots.isdisjoint(forbidden), path
