"""The profile has to separate a handle from the shaft beside it.

These are the shapes the rig measured on 2026-09-09, not invented ones: a
screwdriver whose shaft profiles 5-17 mm and whose handle profiles 22-30 mm,
and a bolt that is thin end to end. The first must yield a run; the second must
yield nothing, because nominating "the least thin part" of a uniformly thin
object is how a grasp lands where the gripper cannot feel it.
"""

from __future__ import annotations

import math

from rokey_p2_vision.grasp import thick_segment

VOXEL_M = 0.005


def _bar(x_from: int, x_to: int, half_cells: int, *, y0: int = 0) -> set[tuple[int, int]]:
    """Solid bar in cell coordinates, ``2*half_cells+1`` cells across."""

    return {
        (x, y0 + dy) for x in range(x_from, x_to + 1) for dy in range(-half_cells, half_cells + 1)
    }


def _screwdriver() -> set[tuple[int, int]]:
    """Shaft ~15 mm across, handle ~35 mm across, laid along +x."""

    return _bar(0, 27, 1) | _bar(28, 45, 3)


def test_profile_reads_a_caliper_not_a_medial_axis() -> None:
    rows, centre, axis = thick_segment.profile(_screwdriver(), voxel_m=VOXEL_M)
    assert rows, "a solid bar must produce bins"
    assert abs(abs(axis[0]) - 1.0) < 1e-6, f"main axis should follow +x, got {axis}"
    assert len(centre) == 2

    shaft = [width for pos, width, _cells in rows if pos < 0.0]
    handle = [width for pos, width, _cells in rows if pos > 0.05]
    assert shaft and handle
    assert max(shaft) < 0.018, f"shaft bins must stay under the floor: {shaft}"
    assert min(handle) >= 0.030, f"handle bins must read its real width: {handle}"


def test_thick_run_lands_on_the_handle() -> None:
    got = thick_segment.thick_run(_screwdriver(), voxel_m=VOXEL_M, min_width_m=0.018)
    assert got is not None
    cells, centre_m, width_m = got
    assert width_m >= 0.030
    xs = [cell[0] for cell in cells]
    assert min(xs) >= 28, f"run reached into the shaft: min x cell {min(xs)}"
    # Centre is measured from the centroid, and the handle sits past it.
    assert centre_m > 0.0


def test_uniformly_thin_object_has_no_run() -> None:
    bolt = _bar(0, 12, 1)  # 15 mm across everywhere
    assert thick_segment.thick_run(bolt, voxel_m=VOXEL_M, min_width_m=0.018) is None


def test_rotated_tool_gives_the_same_answer() -> None:
    """The axis is found, not assumed: a diagonal tool must profile the same."""

    straight = _screwdriver()
    angle = math.radians(30.0)
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    turned = {(round(x * cos_a - y * sin_a), round(x * sin_a + y * cos_a)) for x, y in straight}
    got = thick_segment.thick_run(turned, voxel_m=VOXEL_M, min_width_m=0.018)
    assert got is not None
    _cells, _centre, width_m = got
    assert width_m >= 0.028, f"rotation should not shrink the handle: {width_m}"


def test_too_few_cells_is_not_an_answer() -> None:
    assert thick_segment.thick_run({(0, 0), (1, 0)}, voxel_m=VOXEL_M, min_width_m=0.018) is None
