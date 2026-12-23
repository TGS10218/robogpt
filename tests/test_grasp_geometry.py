"""Synthetic-fixture tests for Track B grasp geometry.

No camera, bag, or detection_node. Depth is generated in-process as uint16
nested lists so CI stays numpy-free.
"""

from __future__ import annotations

import ast
import importlib.util
import math
import sys
from pathlib import Path
from types import ModuleType

import pytest

GRASP_DIR = (
    Path(__file__).resolve().parents[1] / "ros2" / "rokey_p2_vision" / "rokey_p2_vision" / "grasp"
)
GEOMETRY_PATH = GRASP_DIR / "geometry.py"
FORBIDDEN_IMPORTS = frozenset(
    {"rclpy", "sensor_msgs", "ultralytics", "numpy", "cv2", "tf2", "tf2_ros", "tf2_geometry_msgs"}
)


def _load_geometry() -> ModuleType:
    parent_name = "rokey_p2_vision"
    pkg_name = "rokey_p2_vision.grasp"
    parent = sys.modules.get(parent_name)
    if parent is None:
        parent = ModuleType(parent_name)
        parent.__path__ = [str(GRASP_DIR.parent)]
        sys.modules[parent_name] = parent
    pkg = sys.modules.get(pkg_name)
    if pkg is None:
        pkg = ModuleType(pkg_name)
        pkg.__path__ = [str(GRASP_DIR)]
        pkg.__file__ = str(GRASP_DIR / "__init__.py")
        sys.modules[pkg_name] = pkg

    types_name = f"{pkg_name}.types"
    if types_name not in sys.modules:
        types_spec = importlib.util.spec_from_file_location(types_name, GRASP_DIR / "types.py")
        if types_spec is None or types_spec.loader is None:
            raise RuntimeError("cannot load grasp types")
        types_mod = importlib.util.module_from_spec(types_spec)
        sys.modules[types_name] = types_mod
        types_spec.loader.exec_module(types_mod)

    geo_name = f"{pkg_name}.geometry"
    loaded = sys.modules.get(geo_name)
    if loaded is not None and hasattr(loaded, "propose_grasps"):
        return loaded
    spec = importlib.util.spec_from_file_location(geo_name, GEOMETRY_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load grasp geometry from {GEOMETRY_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[geo_name] = module
    spec.loader.exec_module(module)
    return module


GEO = _load_geometry()
propose_grasps = GEO.propose_grasps
GraspRegion = sys.modules["rokey_p2_vision.grasp.types"].GraspRegion

IMAGE_WIDTH = 120
IMAGE_HEIGHT = 90
FX = 300.0
FY = 300.0
CX = IMAGE_WIDTH / 2.0
CY = IMAGE_HEIGHT / 2.0
DEPTH_SCALE = 0.001
TOP_Z_MM = 400


def _blank_depth() -> list[list[int]]:
    return [[0] * IMAGE_WIDTH for _ in range(IMAGE_HEIGHT)]


def _region(depth: list[list[int]], *, scale: float = DEPTH_SCALE) -> object:
    return GraspRegion(
        label="hammer",
        x=0.0,
        y=0.0,
        width=1.0,
        height=1.0,
        depth=depth,
        depth_scale=scale,
        fx=FX,
        fy=FY,
        cx=CX,
        cy=CY,
        image_width=IMAGE_WIDTH,
        image_height=IMAGE_HEIGHT,
    )


def _fill_box(
    depth: list[list[int]], left: int, top: int, right: int, bottom: int, raw: int
) -> None:
    for row in range(top, bottom):
        for col in range(left, right):
            depth[row][col] = raw


def _fill_ellipse(
    depth: list[list[int]], cu: float, cv: float, rx: float, ry: float, raw: int
) -> None:
    for row in range(IMAGE_HEIGHT):
        for col in range(IMAGE_WIDTH):
            du = ((col + 0.5) - cu) / rx
            dv = ((row + 0.5) - cv) / ry
            if du * du + dv * dv <= 1.0:
                depth[row][col] = raw


def _point_in_polygon(x: float, y: float, vertices: list[tuple[float, float]]) -> bool:
    inside = False
    count = len(vertices)
    for index in range(count):
        x1, y1 = vertices[index]
        x2, y2 = vertices[(index + 1) % count]
        if (y1 > y) != (y2 > y):
            at_x = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < at_x:
                inside = not inside
    return inside


def _fill_polygon(depth: list[list[int]], vertices: list[tuple[float, float]], raw: int) -> None:
    for row in range(IMAGE_HEIGHT):
        for col in range(IMAGE_WIDTH):
            if _point_in_polygon(col + 0.5, row + 0.5, vertices):
                depth[row][col] = raw


def _assert_valid_hypotheses(hypotheses: list[object]) -> None:
    assert hypotheses
    qualities = [item.quality for item in hypotheses]
    assert qualities == sorted(qualities, reverse=True)
    for item in hypotheses:
        assert 0.0 < item.width_m <= GEO.GRIPPER_MAX_APERTURE_M
        assert 0.0 < item.quality <= 1.0
        n = math.sqrt(sum(c * c for c in item.xyzw))
        assert n == pytest.approx(1.0, abs=1e-6)
        approach = _quat_rotate(item.xyzw, (0.0, 0.0, 1.0))
        assert approach[2] == pytest.approx(1.0, abs=0.25)
        assert item.xyz[2] == pytest.approx(0.4 + GEO.GRASP_INSERT_M, abs=0.03)


def _fill_disk(depth: list[list[int]], cu: float, cv: float, radius_px: float, raw: int) -> None:
    r2 = radius_px * radius_px
    for row in range(IMAGE_HEIGHT):
        for col in range(IMAGE_WIDTH):
            du = (col + 0.5) - cu
            dv = (row + 0.5) - cv
            if du * du + dv * dv <= r2:
                depth[row][col] = raw


def _fill_rotated_box(
    depth: list[list[int]],
    cx: float,
    cy: float,
    half_w: float,
    half_h: float,
    angle_rad: float,
    raw: int,
) -> None:
    c = math.cos(angle_rad)
    s = math.sin(angle_rad)
    for row in range(IMAGE_HEIGHT):
        for col in range(IMAGE_WIDTH):
            dx = (col + 0.5) - cx
            dy = (row + 0.5) - cy
            local_x = c * dx + s * dy
            local_y = -s * dx + c * dy
            if abs(local_x) <= half_w and abs(local_y) <= half_h:
                depth[row][col] = raw


def _regular_polygon(
    cx: float, cy: float, radius: float, sides: int, rotation: float = 0.0
) -> list[tuple[float, float]]:
    return [
        (
            cx + radius * math.cos(rotation + 2.0 * math.pi * i / sides),
            cy + radius * math.sin(rotation + 2.0 * math.pi * i / sides),
        )
        for i in range(sides)
    ]


def _px(metres: float) -> float:
    return (metres * FX) / 0.4


def _quat_rotate(
    xyzw: tuple[float, float, float, float], vec: tuple[float, float, float]
) -> tuple[float, float, float]:
    x, y, z, w = xyzw
    vx, vy, vz = vec
    tx = 2.0 * (y * vz - z * vy)
    ty = 2.0 * (z * vx - x * vz)
    tz = 2.0 * (x * vy - y * vx)
    return (
        vx + w * tx + (y * tz - z * ty),
        vy + w * ty + (z * tx - x * tz),
        vz + w * tz + (x * ty - y * tx),
    )


def test_geometry_module_does_not_import_ros_or_detector_sdks() -> None:
    tree = ast.parse(GEOMETRY_PATH.read_text(encoding="utf-8"), filename=str(GEOMETRY_PATH))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".", maxsplit=1)[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module.split(".", maxsplit=1)[0])
    assert roots.isdisjoint(FORBIDDEN_IMPORTS)


def test_geometry_does_not_seat_on_the_support() -> None:
    """Insert is along the lid normal. Table-plane seating stays out."""

    tree = ast.parse(GEOMETRY_PATH.read_text(encoding="utf-8"), filename=str(GEOMETRY_PATH))
    called: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                called.add(node.func.id)
            elif isinstance(node.func, ast.Attribute):
                called.add(node.func.attr)
    assert "seat_point_on_support" not in called
    assert "_insert_along_inward_normal" in called


def test_box_hypothesis_z_is_half_a_finger_inside_the_lid() -> None:
    depth = _blank_depth()
    _fill_box(depth, 30, 30, 90, 60, TOP_Z_MM)
    hypotheses = propose_grasps(_region(depth))
    _assert_valid_hypotheses(hypotheses)
    item = hypotheses[0]
    assert item.xyz[2] == pytest.approx(0.4 + GEO.GRASP_INSERT_M, abs=0.015)
    assert item.xyz[2] != pytest.approx(0.4, abs=0.005)


def test_rg2_constants_match_locked_tip_dimensions() -> None:
    assert GEO.GRIPPER_MAX_APERTURE_M == pytest.approx(0.11)
    assert GEO.FINGER_WIDTH_M == pytest.approx(0.0202)
    assert GEO.FINGER_THICKNESS_M == pytest.approx(0.0114)
    assert GEO.FINGER_LENGTH_M == pytest.approx(0.0298)
    assert GEO.GRASP_INSERT_M == pytest.approx(GEO.FINGER_LENGTH_M / 2.0)
    assert GEO.MIN_GRASP_DEPTH_M == pytest.approx(0.015)
    assert GEO.CLEARANCE_GAP_M == pytest.approx(0.025)
    assert GEO.CLEARANCE_GAP_M > GEO.FINGER_WIDTH_M
    assert GEO.MAX_CONTACT_ANGLE_RAD == pytest.approx(math.radians(30.0))
    assert GEO.CONTACT_RADIUS_M == pytest.approx(GEO.FINGER_THICKNESS_M)
    assert GEO.COM_PROX_WEIGHT == pytest.approx(0.15)
    assert GEO.WIDTH_MARGIN_WEIGHT == pytest.approx(0.3)
    assert GEO.DENSITY_WEIGHT == pytest.approx(0.3)
    assert GEO.ALIGN_WEIGHT == pytest.approx(0.5)
    assert GEO.DEPTH_BONUS == pytest.approx(0.15)
    assert GEO.FILLED_DENSITY == pytest.approx(0.1)
    assert GEO.HANDLE_INSET_M == pytest.approx(0.040)


def test_box_roi_yields_topdown_candidates_sorted_by_quality() -> None:
    # 80 mm x 40 mm top face at 0.4 m. Pixel size = Z/fx = 1.333 mm.
    depth = _blank_depth()
    _fill_box(depth, 30, 30, 90, 60, TOP_Z_MM)

    hypotheses = propose_grasps(_region(depth))

    _assert_valid_hypotheses(hypotheses)
    assert hypotheses[0].width_m == pytest.approx(0.04, abs=0.01)


def test_box_grasp_is_half_finger_inside_the_lid() -> None:
    """A flat top walks +Z by h/2: outward n is camera -Z, into the object is +Z."""

    depth = _blank_depth()
    _fill_box(depth, 30, 30, 90, 60, TOP_Z_MM)
    hypotheses = propose_grasps(_region(depth))
    _assert_valid_hypotheses(hypotheses)
    lid_z = TOP_Z_MM * DEPTH_SCALE
    inside = lid_z + GEO.GRASP_INSERT_M
    for item in hypotheses:
        assert item.xyz[2] == pytest.approx(inside, abs=0.005)
        assert item.xyz[2] != pytest.approx(lid_z, abs=0.005)


def test_insert_follows_the_inward_surface_normal() -> None:
    """A lid tilted in xz: outward n has +x, insert decreases x and increases z."""

    cloud = []
    for i in range(-4, 5):
        for j in range(-4, 5):
            x = i * 0.005
            y = j * 0.005
            cloud.append((x, y, 0.4 + 0.3 * x))
    lid = (0.0, 0.0, 0.4)
    normal = GEO._surface_normal_at(cloud, lid)
    assert normal[2] < 0.0
    assert normal[0] > 0.0
    seated = GEO._insert_along_inward_normal(lid, normal)
    assert seated[2] > lid[2]
    assert seated[0] < lid[0]
    dist = math.sqrt(sum((seated[k] - lid[k]) ** 2 for k in range(3)))
    assert dist == pytest.approx(GEO.GRASP_INSERT_M, abs=1e-9)


def test_sideways_neighborhood_falls_back_to_camera_minus_z() -> None:
    """A vertical wall's PCA axis is sideways. v1 must not walk off the object."""

    cloud = [(0.0, i * 0.005, 0.4 + j * 0.005) for i in range(-4, 5) for j in range(-4, 5)]
    assert GEO._surface_normal_at(cloud, (0.0, 0.0, 0.4)) == (0.0, 0.0, -1.0)


def test_cylinder_disk_prefers_near_diameter_not_rim() -> None:
    # Standing cylinder top: 70 mm diameter disk at 0.4 m.
    depth = _blank_depth()
    radius_px = (0.035 * FX) / 0.4
    _fill_disk(depth, CX, CY, radius_px, TOP_Z_MM)

    hypotheses = propose_grasps(_region(depth))

    _assert_valid_hypotheses(hypotheses)
    assert hypotheses[0].width_m == pytest.approx(0.07, abs=0.015)
    assert max(item.width_m for item in hypotheses) == pytest.approx(0.07, abs=0.015)


def test_square_and_thin_bar_and_ellipse_yield_candidates() -> None:
    square = _blank_depth()
    _fill_box(square, 41, 26, 79, 64, TOP_Z_MM)  # 50.7 mm square
    square_h = propose_grasps(_region(square))
    _assert_valid_hypotheses(square_h)
    assert square_h[0].width_m == pytest.approx(0.051, abs=0.015)

    bar = _blank_depth()
    _fill_box(bar, 26, 38, 94, 52, TOP_Z_MM)  # 90 x 19 mm
    bar_h = propose_grasps(_region(bar))
    _assert_valid_hypotheses(bar_h)
    assert bar_h[0].width_m == pytest.approx(0.019, abs=0.01)

    ellipse = _blank_depth()
    _fill_ellipse(ellipse, CX, CY, (0.045 * FX) / 0.4, (0.02 * FX) / 0.4, TOP_Z_MM)
    ellipse_h = propose_grasps(_region(ellipse))
    _assert_valid_hypotheses(ellipse_h)
    assert ellipse_h[0].width_m < GEO.GRIPPER_MAX_APERTURE_M


def test_com_proximity_is_one_at_centroid_zero_at_span() -> None:
    com = (0.0, 0.0, 0.4)
    assert GEO._com_proximity((0.0, 0.0, 0.4), com, 0.05) == pytest.approx(1.0)
    assert GEO._com_proximity((0.05, 0.0, 0.4), com, 0.05) == pytest.approx(0.0)
    assert GEO._com_proximity((0.025, 0.0, 0.4), com, 0.05) == pytest.approx(0.5)
    assert GEO._com_proximity((0.08, 0.0, 0.4), com, 0.05) == pytest.approx(0.0)


def test_com_proximity_uses_whole_object_not_piece() -> None:
    # Uniform bar: piece COM and object COM coincide. Rank must still be the
    # middle, which is the whole-object centroid.
    bar = _blank_depth()
    _fill_box(bar, 26, 38, 94, 52, TOP_Z_MM)
    hypotheses = propose_grasps(_region(bar))
    _assert_valid_hypotheses(hypotheses)
    assert abs(hypotheses[0].xyz[0]) < 0.02


def test_split_pieces_all_rank_by_quality() -> None:
    # T: fork policy stations on the stem, 40 mm in from the free end.
    depth = _blank_depth()
    _fill_box(depth, 18, 40, 78, 52, TOP_Z_MM)
    _fill_box(depth, 72, 28, 100, 64, TOP_Z_MM)
    hypotheses = propose_grasps(_region(depth))
    _assert_valid_hypotheses(hypotheses)
    assert hypotheses[0].width_m < 0.03


def test_density_score_is_band_occupancy_not_raw_count() -> None:
    thin = 0.02
    fat = 0.06
    expected_thin = GEO._expected_band_cells(thin)
    expected_fat = GEO._expected_band_cells(fat)
    n_thin = max(1, int(round(expected_thin)))
    n_fat = max(1, int(round(expected_fat)))
    assert expected_fat > expected_thin
    assert GEO._density_score(n_thin, 0.0, thin) == pytest.approx(1.0, abs=0.2)
    assert GEO._density_score(n_fat, 0.0, fat) == pytest.approx(1.0, abs=0.2)
    assert GEO._density_score(n_thin * 4, 0.0, thin) == pytest.approx(1.0)
    assert GEO._density_score(n_fat * 4, 0.0, fat) == pytest.approx(1.0)
    assert GEO._density_score(max(1, n_thin // 2), 0.0, thin) == pytest.approx(0.5, abs=0.2)
    assert GEO._density_score(n_thin, 1.0, thin) == pytest.approx(0.1)
    assert GEO._density_score(n_thin, 0.5, thin) == pytest.approx(
        0.5 * GEO._density_score(n_thin, 0.0, thin) + 0.5 * 0.1, abs=1e-9
    )


def _cell_cloud(cells: set[tuple[int, int]]) -> list[tuple[float, float, float]]:
    leaf = GEO.VOXEL_LEAF_M
    return [((ix + 0.5) * leaf, (iy + 0.5) * leaf, 0.4) for ix, iy in sorted(cells)]


def _rect_cells(x0: int, y0: int, x1: int, y1: int) -> set[tuple[int, int]]:
    return {(x, y) for x in range(x0, x1) for y in range(y0, y1)}


def test_shallow_reflex_drop_keeps_t_neck() -> None:
    # Occupancy 4-connected stairs on a T handle used to become extra reflex
    # vertices (4–7 pieces). Grid jags (shallow + short edge) drop; long-legged
    # T-necks stay. Indent-only drop ate plier crotches.
    assert GEO.SHALLOW_REFLEX_M == pytest.approx(1.75 * GEO.VOXEL_LEAF_M)
    assert GEO.GRID_EDGE_M == pytest.approx(2.5 * GEO.VOXEL_LEAF_M)
    head = _rect_cells(0, 0, 14, 4)
    clean = head | _rect_cells(5, 4, 9, 16)
    stair = set(head)
    for iy in range(4, 16):
        dx = 1 if (iy // 2) % 2 else 0
        stair.update((ix + dx, iy) for ix in range(5, 9))
    clean_cloud = _cell_cloud(clean)
    stair_cloud = _cell_cloud(stair)
    clean_pieces, _ = GEO._convex_decompose_xy(clean_cloud, list(range(len(clean_cloud))))
    stair_pieces, _ = GEO._convex_decompose_xy(stair_cloud, list(range(len(stair_cloud))))
    assert len(clean_pieces) == 2
    assert len(stair_pieces) == 2

    # Shallow depth-image T (handle ranking fixture) must still split.
    depth = _blank_depth()
    _fill_box(depth, 18, 40, 78, 52, TOP_Z_MM)
    _fill_box(depth, 72, 28, 100, 64, TOP_Z_MM)
    cloud = GEO._roi_cloud(_region(depth))
    assert cloud is not None
    cloud = GEO._voxel_downsample(cloud, GEO.VOXEL_LEAF_M)
    depth_pieces, depth_cuts = GEO._convex_decompose_xy(cloud, list(range(len(cloud))))
    assert len(depth_pieces) == 2
    assert depth_cuts


def test_narrow_v_handles_split_despite_filled_hull() -> None:
    # Two 15 mm arms, 10 mm crotch. poly/hull ≥ 0.85 used to skip decompose
    # and emit one piece. Long-legged reflex must still cut.
    cells: set[tuple[int, int]] = set()
    length = 14
    width = 3
    open_gap = 2
    for t in range(length):
        gap = round(open_gap * t / (length - 1))
        left_inner = 10 - gap // 2
        right_inner = 11 + (gap - gap // 2)
        for w in range(width):
            cells.add((left_inner - w, t))
            cells.add((right_inner + w, t))
    cloud = _cell_cloud(cells)
    pieces, cuts = GEO._convex_decompose_xy(cloud, list(range(len(cloud))))
    assert len(pieces) >= 2
    assert cuts


def test_pliers_tool_splits_both_handles() -> None:
    renderer = _load_renderer()
    depth = dict(renderer.build_scenes())["pliers-tool"]
    cloud = GEO._roi_cloud(_region(depth))
    assert cloud is not None
    cloud = GEO._voxel_downsample(cloud, GEO.VOXEL_LEAF_M)
    pieces, cuts = GEO._convex_decompose_xy(cloud, list(range(len(cloud))))
    assert len(pieces) >= 2
    assert cuts


def test_one_cell_stair_bar_stays_one_piece() -> None:
    cells: set[tuple[int, int]] = set()
    for ix in range(20):
        dy = 1 if (ix // 2) % 2 else 0
        cells.update((ix, iy + dy) for iy in range(4))
    cloud = _cell_cloud(cells)
    pieces, cuts = GEO._convex_decompose_xy(cloud, list(range(len(cloud))))
    assert len(pieces) == 1
    assert cuts == []


def test_mid_shaft_long_legged_stair_stays_one_piece() -> None:
    # Bolt A1: a 1-cell jog in the middle of a long shaft has two long
    # adjacent edges, so it looked like an object-scale crotch and split
    # the screw at the waist. Collinear shallow jogs must stay one piece.
    # A T-neck is ~90° and still splits (test_shallow_reflex_drop_keeps_t_neck).
    cells: set[tuple[int, int]] = set()
    for iy in range(0, 10):
        cells.update((ix, iy) for ix in range(2, 5))
    for iy in range(10, 22):
        cells.update((ix + 1, iy) for ix in range(2, 5))
    cloud = _cell_cloud(cells)
    pieces, cuts = GEO._convex_decompose_xy(cloud, list(range(len(cloud))))
    assert len(pieces) == 1
    assert cuts == []


def test_axial_tip_stub_merges_into_shaft() -> None:
    # Pliers A1: a handle sometimes splits as a long arm + a distal stub
    # (the blue tip in pliers-1788434754_211597900_1-pieces). The stub's
    # centroid lies on the shaft axis, so it must rejoin. A T-head is
    # perpendicular and still stays two pieces.
    cells: set[tuple[int, int]] = set()
    for ix in range(18):
        cells.update((ix, iy) for iy in range(2))
    for ix in range(14, 18):
        cells.add((ix, 2))
    cloud = _cell_cloud(cells)
    pieces, _cuts = GEO._convex_decompose_xy(cloud, list(range(len(cloud))))
    assert len(pieces) == 1

    # Two collinear shaft halves (bolt waist) also rejoin if a cut survived.
    halves: set[tuple[int, int]] = set()
    for iy in range(0, 10):
        halves.update((ix, iy) for ix in range(3))
    for iy in range(10, 20):
        halves.update((ix, iy) for ix in range(3))
    for extra in ((1, 9), (1, 10)):
        halves.discard(extra)
    split_cloud = _cell_cloud(halves)
    split_pieces, _ = GEO._convex_decompose_xy(split_cloud, list(range(len(split_cloud))))
    assert len(split_pieces) == 1


def test_tapered_bar_ranks_grasp_away_from_thin_tip() -> None:
    # Handle tapers toward +x. Station is 40 mm in from the free end, so rank-1
    # is not the needle tip even though the search window is small.
    depth = _blank_depth()
    _fill_polygon(
        depth,
        [(24.0, 36.0), (24.0, 54.0), (100.0, 47.0), (100.0, 43.0)],
        TOP_Z_MM,
    )
    hypotheses = propose_grasps(_region(depth))
    _assert_valid_hypotheses(hypotheses)
    assert hypotheses[0].width_m < GEO.GRIPPER_MAX_APERTURE_M


def test_fat_head_thin_handle_same_height_ranks_handle() -> None:
    # Same Z: occupancy density saturates on both pieces, so width_margin 0.3
    # must pick the stem. A taller head is a separate depth_bonus question.
    depth = _blank_depth()
    _fill_box(depth, 18, 40, 78, 52, TOP_Z_MM)
    _fill_box(depth, 72, 28, 100, 64, TOP_Z_MM)
    hypotheses = propose_grasps(_region(depth))
    _assert_valid_hypotheses(hypotheses)
    assert hypotheses[0].width_m < 0.03


def test_band_fill_ratio_is_high_across_a_filled_ring() -> None:
    raw = {
        (ix, iy)
        for ix in range(-8, 9)
        for iy in range(-8, 9)
        if 4.0 <= math.hypot(ix + 0.5, iy + 0.5) < 8.0
    }
    occupied = GEO._fill_occupancy_holes(raw)
    filled = occupied - raw
    assert filled
    origin = (0.0, 0.0, 0.4)
    ratio = GEO._band_fill_ratio(
        occupied,
        filled,
        origin,
        (1.0, 0.0, 0.0),
        (0.0, 1.0, 0.0),
        0.0,
        GEO.FINGER_THICKNESS_M / 2.0,
        -8 * GEO.VOXEL_LEAF_M,
        8 * GEO.VOXEL_LEAF_M,
    )
    assert ratio > 0.25
    empty_filled = GEO._band_fill_ratio(
        occupied,
        set(),
        origin,
        (1.0, 0.0, 0.0),
        (0.0, 1.0, 0.0),
        0.0,
        0.01,
        -1.0,
        1.0,
    )
    assert empty_filled == 0.0


def test_short_key_refuses_and_monkeyspanner_ranks_stem() -> None:
    renderer = _load_renderer()
    scenes = dict(renderer.build_scenes())
    # The key's selected skeleton arm is only 10 mm; no clamped head grasp.
    assert propose_grasps(_region(scenes["key-tool"])) == []
    for name in ("monkeyspanner-tool",):
        hypotheses = propose_grasps(_region(scenes[name]))
        _assert_valid_hypotheses(hypotheses)
        assert hypotheses[0].width_m < 0.04, f"{name} width={hypotheses[0].width_m}"


def test_long_bar_ranks_grasp_near_silhouette_com() -> None:
    # Uniform 90 x 19 mm bar: width/align/density are tied along the shaft, so
    # the whole-silhouette COM term must break the tie toward the middle.
    bar = _blank_depth()
    _fill_box(bar, 26, 38, 94, 52, TOP_Z_MM)
    hypotheses = propose_grasps(_region(bar))
    _assert_valid_hypotheses(hypotheses)
    best = hypotheses[0]
    farthest = max(hypotheses, key=lambda item: abs(item.xyz[0]))
    assert abs(best.xyz[0]) < 0.02
    assert abs(best.xyz[0]) < abs(farthest.xyz[0])
    assert best.quality >= farthest.quality


def test_contact_slope_sum_cancels_at_vertex_not_ramp() -> None:
    rect: list[tuple[float, float]] = []
    f = -0.02
    while f <= 0.02 + 1e-9:
        a = -0.006
        while a <= 0.006 + 1e-9:
            rect.append((f, a))
            a += 0.001
        f += 0.001
    left, right = GEO._silhouette_contact_angles(rect)
    assert left < math.radians(8.0)
    assert right < math.radians(8.0)

    tilt = math.radians(40.0)
    ramp: list[tuple[float, float]] = []
    a = -0.006
    while a <= 0.006 + 1e-9:
        f_left = -0.025 + a * math.tan(tilt)
        f = f_left
        while f <= 0.025 + 1e-9:
            ramp.append((f, a))
            f += 0.001
        a += 0.0005
    left, right = GEO._silhouette_contact_angles(ramp)
    assert abs(left) == pytest.approx(tilt, abs=math.radians(8.0))
    assert abs(left) > GEO.MAX_CONTACT_ANGLE_RAD
    assert abs(right) < math.radians(10.0)

    vertex: list[tuple[float, float]] = []
    a = -0.008
    while a <= 0.008 + 1e-9:
        f_left = -0.025 + 1.4 * abs(a)
        f = f_left
        while f <= 0.025 + 1e-9:
            vertex.append((f, a))
            f += 0.001
        a += 0.0005
    left, right = GEO._silhouette_contact_angles(vertex)
    assert abs(left) < math.radians(10.0)
    assert abs(right) < math.radians(10.0)


def test_opposing_tapers_sum_opening_parallel_shear_does_not() -> None:
    alpha = math.radians(20.0)
    cone: list[tuple[float, float]] = []
    a = -0.008
    while a <= 0.008 + 1e-9:
        half = 0.022 - a * math.tan(alpha)
        f = -half
        while f <= half + 1e-9:
            cone.append((f, a))
            f += 0.001
        a += 0.0005
    left, right = GEO._silhouette_contact_angles(cone)
    steep = GEO._combined_contact_steepness(left, right)
    assert left * right < 0.0
    assert abs(left) == pytest.approx(alpha, abs=math.radians(8.0))
    assert abs(right) == pytest.approx(alpha, abs=math.radians(8.0))
    assert steep == pytest.approx(abs(left) + abs(right), abs=1e-9)
    assert steep > GEO.MAX_CONTACT_ANGLE_RAD

    shear: list[tuple[float, float]] = []
    a = -0.008
    while a <= 0.008 + 1e-9:
        shift = a * math.tan(alpha)
        f = -0.02 + shift
        while f <= 0.02 + shift + 1e-9:
            shear.append((f, a))
            f += 0.001
        a += 0.0005
    left, right = GEO._silhouette_contact_angles(shear)
    steep = GEO._combined_contact_steepness(left, right)
    assert left * right > 0.0
    assert steep == pytest.approx(max(abs(left), abs(right)), abs=1e-9)
    assert steep < GEO.MAX_CONTACT_ANGLE_RAD
    assert steep == pytest.approx(alpha, abs=math.radians(8.0))

    ramp_vs_flat: list[tuple[float, float]] = []
    a = -0.008
    while a <= 0.008 + 1e-9:
        f_left = -0.022 + a * math.tan(alpha)
        f = f_left
        while f <= 0.022 + 1e-9:
            ramp_vs_flat.append((f, a))
            f += 0.001
        a += 0.0005
    left, right = GEO._silhouette_contact_angles(ramp_vs_flat)
    steep = GEO._combined_contact_steepness(left, right)
    assert steep == pytest.approx(max(abs(left), abs(right)), abs=1e-9)
    assert min(abs(left), abs(right)) < GEO.WEDGE_PAIR_MIN_RAD


def test_triangle_short_skeleton_arm_refuses_unrestricted_grasp() -> None:
    triangle = _blank_depth()
    _fill_polygon(
        triangle,
        [(60.0, 18.0), (92.0, 68.0), (28.0, 68.0)],
        TOP_Z_MM,
    )
    hypotheses = propose_grasps(_region(triangle))
    # Altitude is ~67 mm but the endpoint-to-junction arm is only 24.1 mm.
    assert hypotheses == []


def test_hexagon_l_and_diamond() -> None:
    hexagon = _blank_depth()
    _fill_polygon(hexagon, _regular_polygon(CX, CY, _px(0.035), 6, 0.0), TOP_Z_MM)
    hex_h = propose_grasps(_region(hexagon))
    _assert_valid_hypotheses(hex_h)
    assert hex_h[0].width_m > 0.05

    el = _blank_depth()
    _fill_box(el, 28, 32, 88, 46, TOP_Z_MM)
    _fill_box(el, 28, 32, 42, 68, TOP_Z_MM)
    el_h = propose_grasps(_region(el))
    _assert_valid_hypotheses(el_h)

    diamond = _blank_depth()
    _fill_polygon(
        diamond,
        [(60.0, 20.0), (88.0, 45.0), (60.0, 70.0), (32.0, 45.0)],
        TOP_Z_MM,
    )
    diamond_h = propose_grasps(_region(diamond))
    _assert_valid_hypotheses(diamond_h)
    assert diamond_h[0].width_m <= GEO.GRIPPER_MAX_APERTURE_M


def test_kite_ranks_left_right_waist_over_taper() -> None:
    kite = _blank_depth()
    _fill_polygon(kite, [(60.0, 16.0), (82.0, 40.0), (60.0, 74.0), (38.0, 40.0)], TOP_Z_MM)
    kite_h = propose_grasps(_region(kite))
    _assert_valid_hypotheses(kite_h)
    # Waist ≈ 54 mm (left/right vertices). The lower taper is ~24 mm.
    assert kite_h[0].width_m == pytest.approx(0.054, abs=0.012)


def test_star_short_arm_does_not_recover_unrestricted_grasp() -> None:
    renderer = _load_renderer()
    star = dict(renderer.build_scenes())["star-5"]
    star_h = propose_grasps(_region(star))
    assert star_h == []  # 33.3 mm arm cannot provide a 40 mm station.


def test_u_and_l_and_plus_prefer_wall_thickness() -> None:
    u_shape = _blank_depth()
    _fill_box(u_shape, 32, 28, 88, 70, TOP_Z_MM)
    _fill_box(u_shape, 46, 28, 74, 56, 0)
    u_h = propose_grasps(_region(u_shape))
    _assert_valid_hypotheses(u_h)
    assert u_h[0].width_m < 0.03

    el = _blank_depth()
    _fill_box(el, 28, 32, 88, 46, TOP_Z_MM)
    _fill_box(el, 28, 32, 42, 68, TOP_Z_MM)
    el_h = propose_grasps(_region(el))
    _assert_valid_hypotheses(el_h)
    assert el_h[0].width_m < 0.03

    plus = _blank_depth()
    _fill_box(plus, 52, 22, 68, 68, TOP_Z_MM)
    _fill_box(plus, 32, 38, 88, 52, TOP_Z_MM)
    plus_h = propose_grasps(_region(plus))
    assert plus_h == []  # 30 mm arm; junction is not a replacement station.


def test_rotated_bar_stadium_c_plus_pentagon_parallelogram() -> None:
    rotated = _blank_depth()
    _fill_rotated_box(rotated, CX, CY, _px(0.045), _px(0.010), math.radians(25.0), TOP_Z_MM)
    rotated_h = propose_grasps(_region(rotated))
    _assert_valid_hypotheses(rotated_h)
    assert rotated_h[0].width_m == pytest.approx(0.020, abs=0.012)

    stadium = _blank_depth()
    _fill_rotated_box(stadium, CX, CY, _px(0.028), _px(0.012), 0.0, TOP_Z_MM)
    _fill_disk(stadium, CX - _px(0.028), CY, _px(0.012), TOP_Z_MM)
    _fill_disk(stadium, CX + _px(0.028), CY, _px(0.012), TOP_Z_MM)
    stadium_h = propose_grasps(_region(stadium))
    _assert_valid_hypotheses(stadium_h)
    assert stadium_h[0].width_m < 0.035

    c_shape = _blank_depth()
    _fill_box(c_shape, 32, 24, 88, 66, TOP_Z_MM)
    _fill_box(c_shape, 50, 36, 88, 54, 0)
    c_h = propose_grasps(_region(c_shape))
    _assert_valid_hypotheses(c_h)

    plus = _blank_depth()
    _fill_box(plus, 52, 22, 68, 68, TOP_Z_MM)
    _fill_box(plus, 32, 38, 88, 52, TOP_Z_MM)
    plus_h = propose_grasps(_region(plus))
    assert plus_h == []

    chevron = _blank_depth()
    _fill_polygon(
        chevron,
        [
            (60.0, 72.0),
            (26.0, 22.0),
            (42.0, 22.0),
            (60.0, 52.0),
            (78.0, 22.0),
            (94.0, 22.0),
        ],
        TOP_Z_MM,
    )
    chevron_h = propose_grasps(_region(chevron))
    # A thick V still has pinchable arms; empty or a short-arm grasp are both ok.
    if chevron_h:
        _assert_valid_hypotheses(chevron_h)

    pentagon = _blank_depth()
    _fill_polygon(pentagon, _regular_polygon(CX, CY, _px(0.035), 5, -math.pi / 2), TOP_Z_MM)
    pent_h = propose_grasps(_region(pentagon))
    # Regular pentagon has no parallel pair; empty is an allowed fail-closed outcome.
    if pent_h:
        _assert_valid_hypotheses(pent_h)

    parallelogram = _blank_depth()
    _fill_polygon(
        parallelogram,
        [(28.0, 32.0), (86.0, 32.0), (98.0, 58.0), (40.0, 58.0)],
        TOP_Z_MM,
    )
    para_h = propose_grasps(_region(parallelogram))
    _assert_valid_hypotheses(para_h)

    trapezoid = _blank_depth()
    _fill_polygon(
        trapezoid,
        [(42.0, 28.0), (78.0, 28.0), (96.0, 62.0), (24.0, 62.0)],
        TOP_Z_MM,
    )
    trap_h = propose_grasps(_region(trapezoid))
    _assert_valid_hypotheses(trap_h)

    right_triangle = _blank_depth()
    _fill_polygon(
        right_triangle,
        [(30.0, 22.0), (90.0, 22.0), (30.0, 70.0)],
        TOP_Z_MM,
    )
    rt_h = propose_grasps(_region(right_triangle))
    assert rt_h == []  # 29.1 mm selected arm cannot contain the station.


def test_object_wider_than_rg2_stroke_returns_no_candidates() -> None:
    # Full-frame rectangle ≈ 160 mm x 120 mm; both PCA axes exceed d=110 mm.
    depth = _blank_depth()
    _fill_box(depth, 0, 0, IMAGE_WIDTH, IMAGE_HEIGHT, TOP_Z_MM)

    assert propose_grasps(_region(depth)) == []


def test_empty_depth_returns_no_candidates() -> None:
    assert propose_grasps(_region(_blank_depth())) == []


def test_object_only_roi_is_not_stripped() -> None:
    """A tight bbox that is only the object must not RANSAC-delete the lid."""

    depth = _blank_depth()
    _fill_box(depth, 30, 30, 90, 60, TOP_Z_MM)
    cloud = GEO._roi_cloud(_region(depth))
    assert cloud is not None
    stripped = GEO._strip_roi_support(cloud)
    assert len(stripped) == len(cloud)


def test_roi_table_plane_is_stripped_so_grasp_z_is_not_table_height() -> None:
    """Table at 400 mm + object lid at 381 mm: mixed median is the table.

    Grasp Z used the cloud median as fallback, so 19 mm of table leaked in.
    ROI RANSAC must drop the farther plane when a raised cluster remains.
    """

    depth = [[400] * IMAGE_WIDTH for _ in range(IMAGE_HEIGHT)]
    _fill_box(depth, 40, 25, 90, 65, 381)
    cloud = GEO._roi_cloud(_region(depth))
    assert cloud is not None
    mixed_median = sorted(p[2] for p in cloud)[len(cloud) // 2]
    assert mixed_median == pytest.approx(0.400, abs=0.002)

    stripped = GEO._strip_roi_support(cloud)
    zs = [p[2] for p in stripped]
    assert zs
    assert max(zs) < 0.400 - 0.010
    assert min(zs) == pytest.approx(0.381, abs=0.003)

    hypotheses = propose_grasps(_region(depth))
    _assert_valid_hypotheses(hypotheses)
    assert hypotheses[0].xyz[2] == pytest.approx(0.381 + GEO.GRASP_INSERT_M, abs=0.01)


def test_roi_holes_do_not_refuse_the_whole_object() -> None:
    """Live aligned depth is ~3% zeros (detection_node docstring). Those are
    holes, not a corrupted frame. One NaN in the box is the same absence.
    """

    depth = _blank_depth()
    _fill_box(depth, 30, 30, 90, 60, TOP_Z_MM)
    punched = 0
    for row in range(30, 60):
        for col in range(40, 80):
            if (row + col) % 33 == 0:
                depth[row][col] = 0
                punched += 1
    assert punched > 0
    holed = propose_grasps(_region(depth))
    _assert_valid_hypotheses(holed)

    nan_depth: list[list[float]] = [[float(value) for value in row] for row in depth]
    nan_depth[45][60] = float("nan")
    nan_depth[46][61] = float("-inf")
    nan_depth[47][62] = -1.0
    _assert_valid_hypotheses(propose_grasps(_region(nan_depth)))


def test_invalid_depth_scale_returns_no_candidates() -> None:
    depth = _blank_depth()
    _fill_box(depth, 30, 30, 90, 60, TOP_Z_MM)

    assert propose_grasps(_region(depth, scale=0.0)) == []
    assert propose_grasps(_region(depth, scale=float("nan"))) == []
    assert propose_grasps(_region(depth, scale=-0.001)) == []


def test_native_depth_shape_mismatch_returns_no_candidates() -> None:
    native = [[1000] * 848 for _ in range(480)]
    req = GraspRegion(
        label="hammer",
        x=0.1,
        y=0.1,
        width=0.2,
        height=0.2,
        depth=native,
        depth_scale=0.001,
        fx=FX,
        fy=FY,
        cx=640.0,
        cy=360.0,
        image_width=1280,
        image_height=720,
    )

    assert propose_grasps(req) == []


RENDER_PATH = Path(__file__).resolve().parents[1] / "scripts" / "render_grasp_geometry.py"


def test_order_groups_by_com_nearest_xy_first() -> None:
    cloud = [
        (0.0, 0.0, 0.4),
        (0.01, 0.0, 0.4),
        (1.0, 1.0, 0.4),
        (1.01, 1.0, 0.4),
    ]
    near = [0, 1]
    far = [2, 3]
    ordered = GEO._order_groups_by_com(cloud, [far, near], (0.0, 0.0, 0.4))
    assert ordered[0] == near
    assert ordered[1] == far


def _load_renderer() -> ModuleType:
    name = "render_grasp_geometry"
    loaded = sys.modules.get(name)
    if loaded is not None and hasattr(loaded, "build_scenes"):
        return loaded
    spec = importlib.util.spec_from_file_location(name, RENDER_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load grasp preview renderer")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_synthetic_catalog_has_at_least_fifty_shapes() -> None:
    renderer = _load_renderer()
    scenes = renderer.build_scenes()
    names = [name for name, _ in scenes]
    assert len(scenes) >= 50
    assert len(names) == len(set(names))
    assert renderer.TOOL_SCENE_NAMES.issubset(set(names))

    empty_ok = renderer.EMPTY_SCENE_NAMES
    maybe_empty = renderer.MAY_BE_EMPTY_SCENE_NAMES
    # #627 hotfix policy: these fixed scenes have no valid 40 mm handle
    # station (or no feasible cross-handle chord there). Do not revive them
    # by widening the station window or treating a rejected tool as a bar.
    refused_stations = {
        "triangle",
        "right-triangle",
        "plus",
        "t-shape",
        "house",
        "star-5",
        "hammer-tool",
        "nail-tool",
        "mug-handle",
        "scissors-tool",
        "fork-tool",
        "spoon-tool",
        "key-tool",
        "bottle",
        "hook-tool",
    }
    for name, depth in scenes:
        hypotheses = propose_grasps(_region(depth))
        if name in empty_ok or name in refused_stations:
            assert hypotheses == [], name
            continue
        if name in maybe_empty:
            if hypotheses:
                _assert_valid_hypotheses(hypotheses)
            continue
        assert hypotheses, name
        _assert_valid_hypotheses(hypotheses)

    scenes_dict = dict(scenes)
    for tool_name in renderer.HANDLE_WIDTH_SCENE_NAMES:
        tool_hyps = propose_grasps(_region(scenes_dict[tool_name]))
        if tool_name in refused_stations:
            assert tool_hyps == [], tool_name
            continue
        assert tool_hyps, tool_name
        assert tool_hyps[0].width_m < 0.04, f"{tool_name} width too wide: {tool_hyps[0].width_m}"


def test_preview_marks_open_gaps_and_enclosed_cspace() -> None:
    renderer = _load_renderer()
    scenes = dict(renderer.build_scenes())

    u_open, u_closed = renderer._gap_masks(scenes["u-shape"])
    ring_open, ring_closed = renderer._gap_masks(scenes["annulus"])
    square_open, square_closed = renderer._gap_masks(scenes["square-50mm"])
    assert len(u_open) > 50
    assert len(u_closed) < 20
    assert len(ring_closed) > 50
    assert len(ring_open) < 30
    assert len(square_open) + len(square_closed) < 30

    grid, cuts = renderer._decompose_preview(scenes["u-shape"])
    piece_ids = {cell for row in grid for cell in row if cell >= 0}
    assert len(piece_ids) >= 2
    assert cuts
    painted = sum(1 for row in grid for cell in row if cell >= 0)
    occupied = sum(1 for row in scenes["u-shape"] for raw in row if raw > 0)
    assert painted > occupied // 2


def test_box_top_point_is_the_near_rim_not_the_floor() -> None:
    depth = _blank_depth()
    _fill_box(depth, 30, 20, 90, 70, 450)
    _fill_box(depth, 30, 20, 90, 24, 350)
    _fill_box(depth, 30, 66, 90, 70, 350)
    _fill_box(depth, 30, 20, 34, 70, 350)
    _fill_box(depth, 86, 20, 90, 70, 350)
    point = GEO.box_top_point(_region(depth))
    assert point is not None
    assert point[2] == pytest.approx(0.350, abs=0.005)
    assert point[2] < 0.400


def test_box_top_point_is_none_when_the_roi_has_no_depth() -> None:
    assert GEO.box_top_point(_region(_blank_depth())) is None


def test_box_top_point_refuses_a_non_finite_percentile() -> None:
    depth = _blank_depth()
    _fill_box(depth, 40, 30, 80, 60, 400)
    assert GEO.box_top_point(_region(depth), nearest_percent=0.0) is None
    assert GEO.box_top_point(_region(depth), nearest_percent=float("nan")) is None
