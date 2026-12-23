"""Depth sees a lid, never a middle.

Every point in the ROI cloud is on the surface facing the camera, so a grasp
built from that cloud is aimed at the top of the object. Measured on the rig
2026-09-09 21:1x: candidate z 78.6 mm with the tool's top at 79.8 mm and its
middle at 68.4 mm; the round that followed closed to 31.0 mm "with nothing
held", the pads having stopped above the tool.

The support plane is the only other surface this pipeline knows, and the node
already finds it to remove the table. These tests pin what seating on it means.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ros2" / "rokey_p2_vision"))

from rokey_p2_vision.grasp.table_remove import (  # noqa: E402
    SEAT_FLOOR_M,
    SupportPlane,
    seat_point_on_support,
)

# Camera z is distance, so the table is farther than what stands on it.
TABLE_Z = 1.000
DOWN = SupportPlane(normal=(0.0, 0.0, -1.0), origin=(0.0, 0.0, TABLE_Z), inliers=())
UP = SupportPlane(normal=(0.0, 0.0, 1.0), origin=(0.0, 0.0, TABLE_Z), inliers=())


def _top(height_m: float) -> tuple[float, float, float]:
    return (0.0, 0.0, TABLE_Z - height_m)


# 09-09 21:1x screwdriver, millimetres in the robot base (Z up).
# Standing height is frame-free; this file's camera z is distance, so the
# table is farther than the lid and the same drop is TABLE_Z - height.
SCREWDRIVER_TOP_M = 0.0798
SCREWDRIVER_MIDDLE_M = 0.0684
SCREWDRIVER_TABLE_M = 0.0571
PAD_CLEARANCE_M = 0.003


def test_a_lid_becomes_a_middle() -> None:
    """23 mm standing on the table is grasped 11.5 mm below its top."""

    seated = seat_point_on_support(_top(0.023), DOWN)
    assert seated[2] == pytest.approx(TABLE_Z - 0.0115, abs=1e-9)


def test_the_measured_screwdriver_seats_near_68_mm() -> None:
    """Visible top 79.8 mm, table 57.1 mm → middle ≈ 68.4 mm, not the lid."""

    height = SCREWDRIVER_TOP_M - SCREWDRIVER_TABLE_M
    seated = seat_point_on_support(_top(height), DOWN)
    standing = TABLE_Z - seated[2]
    expect = SCREWDRIVER_MIDDLE_M - SCREWDRIVER_TABLE_M
    assert standing == pytest.approx(expect, abs=5e-4)
    # Base-frame reconstruction of the seated height.
    assert SCREWDRIVER_TABLE_M + standing == pytest.approx(SCREWDRIVER_MIDDLE_M, abs=5e-4)


def test_seating_does_not_bake_in_pad_clearance() -> None:
    """DESCEND's 3 mm is an approach back-off, not a second half-thickness."""

    height = SCREWDRIVER_TOP_M - SCREWDRIVER_TABLE_M
    seated = seat_point_on_support(_top(height), DOWN)
    standing = TABLE_Z - seated[2]
    expect = SCREWDRIVER_MIDDLE_M - SCREWDRIVER_TABLE_M
    assert standing == pytest.approx(expect, abs=5e-4)
    assert standing != pytest.approx(expect - PAD_CLEARANCE_M, abs=5e-4)
    assert standing != pytest.approx(expect + PAD_CLEARANCE_M, abs=5e-4)


def test_the_normal_may_point_either_way() -> None:
    """RANSAC does not promise a side. The answer must not depend on it."""

    assert seat_point_on_support(_top(0.023), DOWN) == seat_point_on_support(_top(0.023), UP)


def test_a_flat_thing_is_left_alone() -> None:
    """Under the floor there is no middle worth reaching for."""

    flat = _top(0.003)
    assert seat_point_on_support(flat, DOWN) == flat


def test_seating_never_crosses_the_floor() -> None:
    """Just above the floor, the drop is clipped, not skipped."""

    height = SEAT_FLOOR_M * 1.5
    seated = seat_point_on_support(_top(height), DOWN)
    standing_after = TABLE_Z - seated[2]
    assert standing_after >= SEAT_FLOOR_M - 1e-12
    assert standing_after < height


def test_a_point_on_the_plane_does_not_move() -> None:
    assert seat_point_on_support((0.0, 0.0, TABLE_Z), DOWN) == (0.0, 0.0, TABLE_Z)


def test_seating_moves_along_the_plane_normal_not_z() -> None:
    """A tilted support seats along its own normal."""

    normal = (0.6, 0.0, -0.8)
    tilted = SupportPlane(normal=normal, origin=(0.0, 0.0, TABLE_Z), inliers=())
    point = (-0.06, 0.0, TABLE_Z - 0.08)
    height = sum((point[i] - (0.0, 0.0, TABLE_Z)[i]) * normal[i] for i in range(3))
    assert height > 2 * SEAT_FLOOR_M, "the fixture must stand clear of the floor rule"

    seated = seat_point_on_support(point, tilted)

    drop = height / 2.0
    assert seated[0] == pytest.approx(point[0] - normal[0] * drop, abs=1e-9)
    assert seated[1] == pytest.approx(point[1] - normal[1] * drop, abs=1e-9)
    assert seated[2] == pytest.approx(point[2] - normal[2] * drop, abs=1e-9)


def test_fraction_and_floor_are_checked() -> None:
    with pytest.raises(ValueError):
        seat_point_on_support(_top(0.02), DOWN, fraction=0.0)
    with pytest.raises(ValueError):
        seat_point_on_support(_top(0.02), DOWN, fraction=1.5)
    with pytest.raises(ValueError):
        seat_point_on_support(_top(0.02), DOWN, floor_m=-0.001)


def test_a_nearer_plane_does_not_lift_the_grasp_fifty_mm() -> None:
    """A plane 100 mm in front of the lid would pull the pose 50 mm toward
    the camera if seating always walked to the plane. That is world-up for
    a downward camera, and it is the hover reported after #651 on the rig.
    """

    lid = _top(0.023)
    nearer = SupportPlane(
        normal=(0.0, 0.0, -1.0),
        origin=(0.0, 0.0, lid[2] - 0.100),
        inliers=(),
    )
    assert nearer.origin[2] < lid[2]
    assert seat_point_on_support(lid, nearer) == lid
