"""Contract tests for ROS-independent detection-pose deprojection."""

from __future__ import annotations

import importlib.util
import random
from pathlib import Path

import pytest

POSE_PATH = (
    Path(__file__).resolve().parents[1] / "ros2" / "rokey_p2_vision" / "rokey_p2_vision" / "pose.py"
)
SPEC = importlib.util.spec_from_file_location("rokey_p2_vision.pose", POSE_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"cannot load pose module from {POSE_PATH}")
POSE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(POSE)
deproject_detection_pose = POSE.deproject_detection_pose

INTRINSICS = {
    "fx": 100.0,
    "fy": 200.0,
    "cx": 3.5,
    "cy": 0.5,
    "width": 8,
    "height": 4,
}
BBOX = {"x": 0.5, "y": 0.25, "width": 0.25, "height": 0.5}


def test_uniform_roi_matches_hand_calculated_camera_point() -> None:
    # ROI = x[4:6], y[1:3], so (u, v) = (4.5, 1.5). With Z = 2000 *
    # 0.001 = 2 m: X = (4.5 - 3.5) * 2 / 100 = 0.02 m and
    # Y = (1.5 - 0.5) * 2 / 200 = 0.01 m.
    depth = [[2000] * 8 for _ in range(4)]

    point = deproject_detection_pose(BBOX, depth, INTRINSICS, depth_scale=0.001)

    assert point == pytest.approx((0.02, 0.01, 2.0))


def test_zero_samples_are_excluded_from_roi_median() -> None:
    depth = [[0] * 8 for _ in range(4)]
    depth[1][4:6] = [0, 1000]
    depth[2][4:6] = [0, 3000]

    point = deproject_detection_pose(BBOX, depth, INTRINSICS, depth_scale=0.001)

    assert point[2] == pytest.approx(2.0)


def test_all_zero_roi_fails_instead_of_returning_camera_origin() -> None:
    with pytest.raises(ValueError, match="no valid depth"):
        deproject_detection_pose(
            BBOX,
            [[0] * 8 for _ in range(4)],
            INTRINSICS,
            depth_scale=0.001,
        )


def test_rejects_native_depth_shape_for_non_square_color_intrinsics() -> None:
    class NativeDepthShape:
        shape = (480, 848)

        def __getitem__(self, index: int) -> list[int]:
            return [1000] * self.shape[1]

    color_intrinsics = INTRINSICS | {"width": 1280, "height": 720}

    with pytest.raises(ValueError, match="dimensions must match"):
        deproject_detection_pose(
            {"x": 0.1, "y": 0.1, "width": 0.1, "height": 0.1},
            NativeDepthShape(),
            color_intrinsics,
            depth_scale=0.001,
        )


@pytest.mark.parametrize("depth_scale", [0.0, -0.001, float("nan")])
def test_rejects_invalid_depth_scale(depth_scale: float) -> None:
    with pytest.raises(ValueError, match="depth_scale"):
        deproject_detection_pose(
            BBOX,
            [[1000] * 8 for _ in range(4)],
            INTRINSICS,
            depth_scale=depth_scale,
        )


@pytest.mark.parametrize(
    "override",
    [
        {"fx": 0.0},
        {"fx": float("nan")},
        {"fy": 0.0},
        {"fy": float("inf")},
    ],
)
def test_rejects_invalid_focal_lengths(override: dict[str, float]) -> None:
    with pytest.raises(ValueError, match=r"fx|fy"):
        deproject_detection_pose(
            BBOX,
            [[1000] * 8 for _ in range(4)],
            INTRINSICS | override,
            depth_scale=0.001,
        )


def test_clamps_partly_outside_bbox_and_rejects_empty_clamped_roi() -> None:
    depth = [[1000] * 8 for _ in range(4)]

    point = deproject_detection_pose(
        {"x": -0.25, "y": 0.25, "width": 0.5, "height": 0.5},
        depth,
        INTRINSICS,
        depth_scale=0.001,
    )
    assert point[2] == pytest.approx(1.0)

    with pytest.raises(ValueError, match="empty after clamping"):
        deproject_detection_pose(
            {"x": 1.1, "y": 0.25, "width": 0.1, "height": 0.5},
            depth,
            INTRINSICS,
            depth_scale=0.001,
        )


def test_center_hole_succeeds_from_surrounding_valid_depths() -> None:
    depth = [[1000] * 3 for _ in range(3)]
    depth[1][1] = 0
    intrinsics = {"fx": 100.0, "fy": 100.0, "cx": 1.0, "cy": 1.0, "width": 3, "height": 3}

    point = deproject_detection_pose(
        {"x": 0.0, "y": 0.0, "width": 1.0, "height": 1.0},
        depth,
        intrinsics,
        depth_scale=0.001,
    )

    assert point == pytest.approx((0.0, 0.0, 1.0))


def test_pixel_bounds_floor_start_and_ceil_end() -> None:
    depth = [[0] * 10 for _ in range(2)]
    depth[0][2:5] = [1000, 2000, 3000]
    intrinsics = {"fx": 100.0, "fy": 100.0, "cx": 3.0, "cy": 0.0, "width": 10, "height": 2}

    point = deproject_detection_pose(
        {"x": 0.26, "y": 0.0, "width": 0.24, "height": 0.5},
        depth,
        intrinsics,
        depth_scale=0.001,
    )

    assert point == pytest.approx((0.0, 0.0, 2.0))


# --- 배열 경로와 루프 경로가 같은 규칙인지 -------------------------------------
#
# `_array_roi_median` 은 `_sequence_roi_median` 의 최적화다. 최적화가 계약을
# 바꾸면 그건 최적화가 아니라 결함이라, 두 경로에 같은 입력을 주고 같은 답이
# 나오는지 확인한다. numpy 는 CI 의존성이 아니므로 없으면 건너뛴다.


def _grid(seed: int, height: int, width: int, *, hole_ratio: float) -> list[list[int]]:
    rng = random.Random(seed)
    return [
        [0 if rng.random() < hole_ratio else rng.randint(1, 4000) for _ in range(width)]
        for _ in range(height)
    ]


@pytest.mark.parametrize("hole_ratio", [0.0, 0.3, 0.9])
@pytest.mark.parametrize("size", [(9, 7), (16, 16), (5, 12)])
def test_array_and_loop_paths_agree(hole_ratio: float, size: tuple[int, int]) -> None:
    numpy = pytest.importorskip("numpy", exc_type=ImportError)
    height, width = size
    grid = _grid(seed=height * width, height=height, width=width, hole_ratio=hole_ratio)

    from_loop = POSE._sequence_roi_median(grid, 0, height, 0, width)
    from_array = POSE._array_roi_median(numpy.array(grid, dtype="uint16"), 0, height, 0, width)

    assert from_array == from_loop


def test_both_paths_reject_an_all_zero_roi_the_same_way() -> None:
    numpy = pytest.importorskip("numpy", exc_type=ImportError)
    grid = [[0, 0], [0, 0]]

    with pytest.raises(ValueError, match="no valid depth samples"):
        POSE._sequence_roi_median(grid, 0, 2, 0, 2)
    with pytest.raises(ValueError, match="no valid depth samples"):
        POSE._array_roi_median(numpy.array(grid, dtype="uint16"), 0, 2, 0, 2)


def test_both_paths_reject_negative_depth_the_same_way() -> None:
    numpy = pytest.importorskip("numpy", exc_type=ImportError)
    grid = [[100.0, -1.0], [100.0, 100.0]]

    with pytest.raises(ValueError, match="finite non-negative"):
        POSE._sequence_roi_median(grid, 0, 2, 0, 2)
    with pytest.raises(ValueError, match="finite non-negative"):
        POSE._array_roi_median(numpy.array(grid, dtype="float32"), 0, 2, 0, 2)


def test_both_paths_reject_nan_depth_the_same_way() -> None:
    # 정수 dtype 은 NaN 을 담을 수 없어 float 배열로만 재현된다.
    numpy = pytest.importorskip("numpy", exc_type=ImportError)
    grid = [[100.0, float("nan")], [100.0, 100.0]]

    with pytest.raises(ValueError, match="finite non-negative"):
        POSE._sequence_roi_median(grid, 0, 2, 0, 2)
    with pytest.raises(ValueError, match="finite non-negative"):
        POSE._array_roi_median(numpy.array(grid, dtype="float32"), 0, 2, 0, 2)


def test_public_function_takes_the_array_path_for_ndarray_input() -> None:
    # 공개 함수가 실제로 배열 경로를 고르는지 — 헬퍼만 맞고 배선이 틀리면
    # 최적화가 런타임에서는 켜지지 않는다.
    numpy = pytest.importorskip("numpy", exc_type=ImportError)
    intrinsics = {"fx": 100.0, "fy": 100.0, "cx": 2.0, "cy": 2.0, "width": 4, "height": 4}
    bbox = {"x": 0.25, "y": 0.25, "width": 0.5, "height": 0.5}
    grid = [[2000] * 4 for _ in range(4)]

    from_loop = deproject_detection_pose(bbox, grid, intrinsics, depth_scale=0.001)
    from_array = deproject_detection_pose(
        bbox, numpy.array(grid, dtype="uint16"), intrinsics, depth_scale=0.001
    )

    assert from_array == from_loop == (-0.01, -0.01, 2.0)
    assert POSE._as_ndarray(numpy.array(grid)) is not None
    assert POSE._as_ndarray(grid) is None
