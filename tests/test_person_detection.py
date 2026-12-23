"""Unit tests for person detection node algorithms and coordinate transforms."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
VISION_PKG_PATH = ROOT / "ros2" / "rokey_p2_vision"
if str(VISION_PKG_PATH) not in sys.path:
    sys.path.insert(0, str(VISION_PKG_PATH))

from rokey_p2_vision.person_detection_node import (  # noqa: E402
    camera_to_base_point,
    deproject_pixel_to_camera,
    get_upper_torso_sample_coords,
    is_torso_center_locked,
    load_handeye_matrix_from_yaml,
    normalize_bbox,
    sample_upper_torso_depth,
    transform_point_4x4,
    zyz_euler_to_rotation_matrix,
)

# ---------------------------------------------------------------------------
# 1. BBox Normalization & Center-Lock Tests
# ---------------------------------------------------------------------------


def test_normalize_bbox_both_formats() -> None:
    bbox1 = {"x_min": 10.0, "y_min": 20.0, "x_max": 100.0, "y_max": 200.0}
    assert normalize_bbox(bbox1) == (10.0, 20.0, 100.0, 200.0)

    bbox2 = {"x": 10.0, "y": 20.0, "width": 90.0, "height": 180.0}
    assert normalize_bbox(bbox2) == (10.0, 20.0, 100.0, 200.0)


def test_is_torso_center_locked_horizontal() -> None:
    frame_w = 640
    frame_h = 480
    cx = 320.0

    # 1. Perfectly centered horizontally: u_center = 320 -> True
    bbox_center = {"x_min": 220.0, "y_min": 50.0, "x_max": 420.0, "y_max": 350.0}
    assert is_torso_center_locked(bbox_center, frame_w, frame_h, cx) is True

    # 2. Shifted right by 8% (< 10% threshold): u_center = 320 + 50 = 370 (50/640 = 0.078) -> True
    bbox_slight_right = {"x_min": 270.0, "y_min": 50.0, "x_max": 470.0, "y_max": 350.0}
    assert is_torso_center_locked(bbox_slight_right, frame_w, frame_h, cx) is True

    # 3. Shifted right by 15% (>= 10% threshold): u_center = 320 + 96 = 416 (96/640 = 0.15) -> False
    bbox_far_right = {"x_min": 316.0, "y_min": 50.0, "x_max": 516.0, "y_max": 350.0}
    assert is_torso_center_locked(bbox_far_right, frame_w, frame_h, cx) is False


def test_is_torso_center_locked_vertical_bounds() -> None:
    frame_w = 640
    frame_h = 480
    cx = 320.0

    # Vertical center too high (v_center = 40, 40/480 = 0.083 < 0.15) -> False
    bbox_too_high = {"x_min": 220.0, "y_min": 0.0, "x_max": 420.0, "y_max": 80.0}
    assert is_torso_center_locked(bbox_too_high, frame_w, frame_h, cx) is False

    # Vertical center too low (v_center = 440, 440/480 = 0.916 > 0.85) -> False
    bbox_too_low = {"x_min": 220.0, "y_min": 400.0, "x_max": 420.0, "y_max": 480.0}
    assert is_torso_center_locked(bbox_too_low, frame_w, frame_h, cx) is False


def test_is_torso_center_locked_bottom_truncated_accepted() -> None:
    """A person sitting/standing at the table with lower body truncated by frame edge."""
    frame_w = 640
    frame_h = 480
    cx = 320.0

    # Bbox bottom reaches bottom frame boundary (y_max >= height - 5)
    bbox_truncated = {"x_min": 200.0, "y_min": 60.0, "x_max": 440.0, "y_max": 478.0}
    assert is_torso_center_locked(bbox_truncated, frame_w, frame_h, cx) is True


# ---------------------------------------------------------------------------
# 2. Upper Torso Depth Sampling Tests
# ---------------------------------------------------------------------------


def test_upper_torso_sample_coordinates() -> None:
    bbox = {"x_min": 100.0, "y_min": 50.0, "x_max": 300.0, "y_max": 250.0}
    # width = 200, height = 200
    # u_sample = 200, v_sample = 50 + 0.55 * 200 = 160
    u, v = get_upper_torso_sample_coords(bbox)
    assert u == pytest.approx(200.0)
    assert v == pytest.approx(160.0)


def test_sample_upper_torso_depth_median_and_ignores_zeros() -> None:
    # 50x50 dummy depth frame (all zeros initially)
    h, w = 50, 50
    depth_grid = [[0.0 for _ in range(w)] for _ in range(h)]

    # Bbox whose chest sample is at (25, 25)
    bbox = {"x_min": 15.0, "y_min": 7.0, "x_max": 35.0, "y_max": 39.727}
    # v_sample: 7 + 0.55 * 32.727 ~= 25.0, u_sample: 25.0

    # Fill 11x11 patch around (25, 25) with known values and zeros (missing depth)
    # Patch covers rows [20..30], cols [20..30]
    # Inject values: half zeros (missing IR depth), half valid values (1200 mm)
    val_count = 0
    for r in range(20, 31):
        for c in range(20, 31):
            if (r + c) % 2 == 0:
                depth_grid[r][c] = 1200.0  # 1.2 m in mm
                val_count += 1
            else:
                depth_grid[r][c] = 0.0  # zero depth

    sampled_m = sample_upper_torso_depth(depth_grid, bbox, depth_scale=0.001, patch_size=11)
    assert sampled_m is not None
    assert sampled_m == pytest.approx(1.2)


def test_sample_upper_torso_depth_range_limits() -> None:
    h, w = 50, 50
    bbox = {"x_min": 15.0, "y_min": 7.0, "x_max": 35.0, "y_max": 39.727}

    # Too close: 0.2m (200 mm) -> should return None (< 0.4m)
    too_close_grid = [[200.0 for _ in range(w)] for _ in range(h)]
    assert sample_upper_torso_depth(too_close_grid, bbox, depth_scale=0.001) is None

    # Too far: 4.0m (4000 mm) -> should return None (> 3.5m)
    too_far_grid = [[4000.0 for _ in range(w)] for _ in range(h)]
    assert sample_upper_torso_depth(too_far_grid, bbox, depth_scale=0.001) is None

    # All zeros (completely missing depth) -> None
    all_zero_grid = [[0.0 for _ in range(w)] for _ in range(h)]
    assert sample_upper_torso_depth(all_zero_grid, bbox, depth_scale=0.001) is None


# ---------------------------------------------------------------------------
# 3. 3D Deprojection & Base Transformation Tests
# ---------------------------------------------------------------------------


def test_deproject_pixel_to_camera() -> None:
    fx, fy = 600.0, 600.0
    cx, cy = 320.0, 240.0

    # Principal ray (u=cx, v=cy, z=1.5) -> (0, 0, 1.5)
    pt = deproject_pixel_to_camera(320.0, 240.0, 1.5, fx, fy, cx, cy)
    assert pt == pytest.approx((0.0, 0.0, 1.5))

    # Offset pixel (u=620, v=240, z=2.0) -> xc = (620-320)*2/600 = 1.0, yc = 0, zc = 2.0
    pt2 = deproject_pixel_to_camera(620.0, 240.0, 2.0, fx, fy, cx, cy)
    assert pt2 == pytest.approx((1.0, 0.0, 2.0))


def test_zyz_euler_to_rotation_matrix_identity() -> None:
    r = zyz_euler_to_rotation_matrix(0.0, 0.0, 0.0)
    for i in range(3):
        for j in range(3):
            expected = 1.0 if i == j else 0.0
            assert r[i][j] == pytest.approx(expected, abs=1e-6)


def test_zyz_euler_to_rotation_matrix_orthogonality() -> None:
    # Arbitrary angles
    r = zyz_euler_to_rotation_matrix(30.0, 45.0, 60.0)

    # R @ R^T should be identity
    rt = [[r[j][i] for j in range(3)] for i in range(3)]
    for i in range(3):
        for j in range(3):
            val = sum(r[i][k] * rt[k][j] for k in range(3))
            expected = 1.0 if i == j else 0.0
            assert val == pytest.approx(expected, abs=1e-6)

    # Determinant should be 1.0
    det = (
        r[0][0] * (r[1][1] * r[2][2] - r[1][2] * r[2][1])
        - r[0][1] * (r[1][0] * r[2][2] - r[1][2] * r[2][0])
        + r[0][2] * (r[1][0] * r[2][1] - r[1][1] * r[2][0])
    )
    assert det == pytest.approx(1.0, abs=1e-6)


def test_zyz_matches_scipy_if_available() -> None:
    pytest.importorskip("scipy")
    from scipy.spatial.transform import Rotation

    angles = [15.0, -35.0, 125.0]
    r_custom = zyz_euler_to_rotation_matrix(*angles)
    r_scipy = Rotation.from_euler("ZYZ", angles, degrees=True).as_matrix()

    for i in range(3):
        for j in range(3):
            assert r_custom[i][j] == pytest.approx(r_scipy[i, j], abs=1e-5)


def test_transform_point_4x4() -> None:
    # Translation matrix by (1, 2, 3)
    mat = [
        [1.0, 0.0, 0.0, 1.0],
        [0.0, 1.0, 0.0, 2.0],
        [0.0, 0.0, 1.0, 3.0],
        [0.0, 0.0, 0.0, 1.0],
    ]
    pt = transform_point_4x4(mat, (10.0, 20.0, 30.0))
    assert pt == pytest.approx((11.0, 22.0, 33.0))


def test_camera_to_base_point_pure_translation() -> None:
    # Gripper at (500mm, 200mm, 300mm), zero rotation
    tcp_mm_deg = [500.0, 200.0, 300.0, 0.0, 0.0, 0.0]

    # Hand-eye: camera is 50mm forward (+Z) of gripper, identity rotation
    identity_handeye = [
        [1.0, 0.0, 0.0, 0.0],
        [0.0, 1.0, 0.0, 0.0],
        [0.0, 0.0, 1.0, 50.0],  # 50 mm
        [0.0, 0.0, 0.0, 1.0],
    ]

    # Point in camera frame: 1.0m directly ahead (+Z)
    pt_cam = (0.0, 0.0, 1.0)

    # Base coords:
    # Gripper base pos: (0.5, 0.2, 0.3) m
    # Camera pos in gripper: (0, 0, 0.05) m
    # Point in camera: (0, 0, 1.0) m
    # Point in base: (0.5, 0.2, 0.3 + 0.05 + 1.0) = (0.5, 0.2, 1.35) m
    pt_base = camera_to_base_point(
        pt_cam,
        tcp_mm_deg,
        handeye_matrix_4x4=identity_handeye,
        handeye_units="millimeter",
    )
    assert pt_base == pytest.approx((0.5, 0.2, 1.35))


def test_load_handeye_matrix_from_actual_yaml() -> None:
    yaml_path = ROOT / "config" / "calibration" / "handeye_gripper2camera.yaml"
    assert yaml_path.is_file()

    matrix, units = load_handeye_matrix_from_yaml(yaml_path)
    assert len(matrix) == 4
    assert len(matrix[0]) == 4
    assert units == "millimeter"
    # Verify values match Phase 1.5 calibration recorded values
    assert matrix[0][0] == pytest.approx(-0.999902522)
    assert matrix[3] == [0.0, 0.0, 0.0, 1.0]
