"""T-QA-MAX / T-QA-3DMAP — 동적 지지면 · 계단 미관측 · 가상 점군 클러스터.

정적 치구와 관측 지지면의 우선순위, 그리고 계단형 모드에서 관측이 없을 때
기계적 하한(-0.020 m)으로 후퇴해 하강을 허용하지 않는 불변식.

3DMAP: 테이블 + 미학습 블록 둘을 점군으로 넣고 RANSAC 지지면을 지운 뒤
ε=15 mm Euclidean 군집이 둘로 나뉘는지, 접점 Z 가 상판과 같은지.

구현을 고치지 않는다. 계단 모드 플래그·has_support_surface 바인더가
dispatch 에 없으면 그 한 건만 xfail 로 잠근다 — 없는 구현을 QA 가
만들어 초록으로 만들지 않는다.
"""

from __future__ import annotations

import inspect
import math
import random
import sys
from collections import deque
from collections.abc import Sequence
from dataclasses import replace
from typing import Any

import pytest
from harness import ROOT

ROBOT_PKG = ROOT / "ros2" / "rokey_p2_robot"
VISION_PKG = ROOT / "ros2" / "rokey_p2_vision"
for _pkg in (ROBOT_PKG, VISION_PKG):
    if str(_pkg) not in sys.path:
        sys.path.insert(0, str(_pkg))

from rokey_p2_robot import dispatch  # noqa: E402
from rokey_p2_robot.dispatch import WorkspaceBox  # noqa: E402
from rokey_p2_vision.grasp.geometry import (  # noqa: E402
    MIN_SEGMENT_POINTS,
    NEIGHBOR_RADIUS_M,
    VOXEL_LEAF_M,
    _radius_neighbors,
    _voxel_downsample,
)
from rokey_p2_vision.grasp.table_remove import (  # noqa: E402
    SEAT_FLOOR_M,
    TABLE_RANSAC_INLIER_M,
    TABLE_RANSAC_ITERS,
    TABLE_RANSAC_SEED,
    _plane_dist,
    _ransac_plane,
)

ENVELOPE_MIN_M = (0.10, -0.60, -0.02)
ENVELOPE_MAX_M = (0.80, 0.60, 0.90)
MECHANICAL_FLOOR_M = ENVELOPE_MIN_M[2]
SPONGE_FLOOR_M = 0.010
STAIR_FLOOR_M = 0.050
STAIR_BELOW_M = 0.045
TARGET_XY = (0.40, 0.0)

_SUPPORT_TOKENS = ("work-surface", "observed support", "support plane", "fixture limit")
_BINDER_NAMES = (
    "apply_support_observation",
    "bind_support_surface",
    "with_support_surface",
    "workspace_for_fixture",
    "workspace_for_request",
    "apply_observed_floor",
    "bind_observed_surface",
)


def _box(*, floor: float | None) -> WorkspaceBox:
    return WorkspaceBox(min_m=ENVELOPE_MIN_M, max_m=ENVELOPE_MAX_M, surface_floor_m=floor)


def _pose(z_m: float) -> tuple[float, float, float]:
    return (TARGET_XY[0], TARGET_XY[1], z_m)


def _names_support_plane(message: str) -> bool:
    lower = message.lower()
    return any(token in lower for token in _SUPPORT_TOKENS)


def _bind_unobserved_stair(box: WorkspaceBox) -> WorkspaceBox | str | None:
    """Production helper that must fail-closed when the stair was not seen.

    Returns None when no helper exists yet.
    """

    for name in _BINDER_NAMES:
        fn = getattr(dispatch, name, None)
        if not callable(fn):
            continue
        params = inspect.signature(fn).parameters
        kwargs: dict[str, Any] = {}
        if "has_support_surface" in params:
            kwargs["has_support_surface"] = False
        for flag in ("stair", "stair_fixture", "stepped"):
            if flag in params:
                kwargs[flag] = True
                break
        try:
            return fn(box, None, **kwargs)
        except TypeError:
            try:
                return fn(box, **kwargs)
            except TypeError:
                continue
    return None


def test_observed_zero_beats_static_sponge_at_the_09_10_boundary() -> None:
    static = _box(floor=SPONGE_FLOOR_M)
    assert static.outside(_pose(0.0026)) is not None
    observed = replace(static, surface_floor_m=0.000)
    assert observed.z_floor_m == pytest.approx(0.000)
    assert observed.outside(_pose(0.0026)) is None
    assert static.outside(_pose(0.0026), observed_surface_floor_m=0.000) is None
    # Just under the observed floor must still refuse — 0 mm is a floor, not
    # a license to use the mechanical -20 mm. Static rewrite has no 5 mm
    # seat gift; the live-plane path does, so -1 mm is checked on the rewrite.
    under = observed.outside(_pose(-0.001))
    assert under is not None
    assert _names_support_plane(under)


def test_observed_50_mm_stair_boundary_table() -> None:
    """관측 50 mm. 45 mm 이하는 지지면 거절. 면 위는 통과."""

    stair = replace(_box(floor=SPONGE_FLOOR_M), surface_floor_m=STAIR_FLOOR_M)
    refused = (0.000, STAIR_BELOW_M, STAIR_FLOOR_M - 1e-6)
    for z_m in refused:
        err = stair.outside(_pose(z_m))
        assert err is not None, f"z={z_m} m must not descend into a 50 mm stair"
        assert _names_support_plane(err)
        assert "reach envelope would allow" in err
        assert f"{MECHANICAL_FLOOR_M:.4f}" in err
    assert stair.outside(_pose(STAIR_FLOOR_M)) is None
    assert stair.outside(_pose(STAIR_FLOOR_M + 0.005)) is None


def test_fixture_below_the_envelope_cannot_lower_mechanical_floor() -> None:
    """관측이 팔보다 낮은 값을 줘도 도달 범위를 내려주지 않는다."""

    box = _box(floor=-0.30)
    assert box.z_floor_m == pytest.approx(MECHANICAL_FLOOR_M)
    err = box.outside(_pose(-0.025))
    assert err is not None
    assert "reach envelope" in err


def test_bare_table_unset_floor_is_not_a_stair() -> None:
    """#718 기본: 치구를 안 박으면 도달 범위만. 계단 미관측과 같은 값이 아니다."""

    bare = _box(floor=None)
    assert bare.z_floor_m == pytest.approx(MECHANICAL_FLOOR_M)
    assert bare.outside(_pose(0.0026)) is None


def test_unobserved_stair_is_fail_closed_not_mechanical_retreat() -> None:
    """계단형 모드 + has_support_surface=False → 즉시 안전 거절.

    기계적 하한 -20 mm 으로 후퇴해 z=0.000 하강을 허용하면 50 mm 단을 들이받는다.
    """

    unobserved = _box(floor=None)
    bound = _bind_unobserved_stair(unobserved)
    if bound is None:
        pytest.xfail(
            "dispatch 에 계단 미관측 바인더가 없다. "
            "WorkspaceBox(surface_floor_m=None) 는 아직 z_floor=-0.020 m 로 후퇴한다"
        )
    if isinstance(bound, str):
        assert bound.strip(), "fail-closed must name why the stair was refused"
        return
    err = bound.outside(_pose(0.000))
    assert err is not None, (
        "unobserved stair must not allow z=0.000 m (that is the mechanical "
        f"envelope retreating to {MECHANICAL_FLOOR_M} m)"
    )
    lower = err.lower()
    assert _names_support_plane(err) or "support" in lower or "fail" in lower
    assert "below the reach envelope minimum" not in err


Vec3 = tuple[float, float, float]
TABLE_CLOUD_Z_M = 0.000
CLUSTER_EPS_M = NEIGHBOR_RADIUS_M  # 15 mm — geometry.py 와 지시서 ε
CLUSTER_MIN_POINTS = MIN_SEGMENT_POINTS  # 50
SUPPORT_STRIP_M = SEAT_FLOOR_M  # 5 mm — PR #727 마진과 같은 값


def _grid_plane(
    *, x0: float, x1: float, y0: float, y1: float, z_m: float, step: float
) -> list[Vec3]:
    points: list[Vec3] = []
    x_m = x0
    while x_m <= x1 + 1e-12:
        y_m = y0
        while y_m <= y1 + 1e-12:
            points.append((x_m, y_m, z_m))
            y_m += step
        x_m += step
    return points


def _filled_cube(*, origin: Vec3, size: float, step: float) -> list[Vec3]:
    points: list[Vec3] = []
    n = int(round(size / step)) + 1
    for i in range(n):
        for j in range(n):
            for k in range(n):
                points.append((origin[0] + i * step, origin[1] + j * step, origin[2] + k * step))
    return points


def _synthetic_table_and_two_blocks() -> list[Vec3]:
    """수평 테이블 + 서로 15 mm 넘게 떨어진 40 mm 큐브 둘 (미학습 오브제)."""

    table = _grid_plane(x0=0.26, x1=0.62, y0=-0.20, y1=0.20, z_m=TABLE_CLOUD_Z_M, step=0.012)
    cube_a = _filled_cube(origin=(0.30, -0.14, 0.006), size=0.040, step=0.008)
    cube_b = _filled_cube(origin=(0.50, 0.08, 0.006), size=0.040, step=0.008)
    return table + cube_a + cube_b


def _euclidean_clusters(
    points: Sequence[Vec3], *, eps_m: float, min_points: int
) -> list[list[Vec3]]:
    """PCL EuclideanClusterExtraction 과 같은 연결요소. DBSCAN 노이즈 분류는 하지 않는다."""

    if not points:
        return []
    neighbors = _radius_neighbors(list(points), eps_m)
    seen = [False] * len(points)
    clusters: list[list[Vec3]] = []
    for seed in range(len(points)):
        if seen[seed]:
            continue
        seen[seed] = True
        queue: deque[int] = deque([seed])
        members = [seed]
        while queue:
            index = queue.popleft()
            for other in neighbors[index]:
                if seen[other]:
                    continue
                seen[other] = True
                queue.append(other)
                members.append(other)
        if len(members) >= min_points:
            clusters.append([points[i] for i in members])
    return clusters


def _support_contact_z(point: Vec3, normal: Vec3, origin: Vec3) -> float:
    dist = _plane_dist(point, normal, origin)
    return point[2] - dist * normal[2]


def test_synthetic_table_strips_and_two_unlabeled_blocks_cluster() -> None:
    """가상 상판 + 블록 둘. 테이블이 지워지고 geometry:object_1/2 두 클러스터."""

    cloud = _voxel_downsample(_synthetic_table_and_two_blocks(), VOXEL_LEAF_M)
    fitted = _ransac_plane(
        cloud,
        random.Random(TABLE_RANSAC_SEED),
        iters=TABLE_RANSAC_ITERS,
        thresh=TABLE_RANSAC_INLIER_M,
        min_inliers=CLUSTER_MIN_POINTS,
    )
    assert fitted is not None, "RANSAC must find the table plane"
    normal, origin, inliers = fitted
    assert abs(normal[2]) >= 0.9, f"support is not horizontal: n={normal}"
    assert origin[2] == pytest.approx(TABLE_CLOUD_Z_M, abs=0.004)
    assert len(inliers) > CLUSTER_MIN_POINTS

    raised = [point for point in cloud if point[2] > origin[2] + SUPPORT_STRIP_M]
    assert raised, "objects must remain after the 5 mm support strip"
    assert max(point[2] for point in raised) > origin[2] + 0.02
    # 상판(z≈0) 점이 잔여 점군에 남지 않는다.
    assert min(point[2] for point in raised) > origin[2] + SUPPORT_STRIP_M - 1e-9

    clusters = _euclidean_clusters(raised, eps_m=CLUSTER_EPS_M, min_points=CLUSTER_MIN_POINTS)
    clusters.sort(key=lambda pts: sum(p[0] for p in pts) / len(pts))
    assert len(clusters) == 2, (
        f"expected 2 objects, got {len(clusters)} sizes={[len(c) for c in clusters]}"
    )
    labels = [f"geometry:object_{index}" for index in range(1, len(clusters) + 1)]
    assert labels == ["geometry:object_1", "geometry:object_2"]

    for cluster, label in zip(clusters, labels, strict=True):
        centroid = (
            sum(p[0] for p in cluster) / len(cluster),
            sum(p[1] for p in cluster) / len(cluster),
            sum(p[2] for p in cluster) / len(cluster),
        )
        contact_z = _support_contact_z(centroid, normal, origin)
        assert contact_z == pytest.approx(TABLE_CLOUD_Z_M, abs=0.005), (
            f"{label} support_surface_point z={contact_z:.4f} ≠ table {TABLE_CLOUD_Z_M}"
        )
        width_xy = max(p[0] for p in cluster) - min(p[0] for p in cluster)
        depth_xy = max(p[1] for p in cluster) - min(p[1] for p in cluster)
        grasp_span = math.hypot(width_xy, depth_xy)
        assert grasp_span <= 0.110 + 0.02, f"{label} span {grasp_span:.3f} m exceeds RG2 110 mm"
