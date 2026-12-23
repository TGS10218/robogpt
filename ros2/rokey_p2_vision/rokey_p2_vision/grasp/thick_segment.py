"""Where the object is thick enough to be felt. Pure Python, no numpy, no ROS.

Why this exists
    The gripper cannot judge anything thinner than its own empty close. On this
    rig an empty close settles at 8.8-9.0 mm (09-09, 40 N; 09-08 read 10.0-10.5),
    so the judgment floor is 11.2 mm: a closure narrower than that reads the same
    as closing on nothing. A grasp aimed at a screwdriver's 8 mm shaft therefore
    cannot succeed *or* be seen to fail — it reports an empty hand either way.

    On 2026-09-09 the planner aimed there repeatedly. Measured on the rig, the
    tool's own profile along its main axis was::

        x 210-280 mm   width  5-17 mm   <- shaft and neck
        x 280-340 mm   width 22-30 mm   <- handle

    and the proposed grasp centre was x = 264.6 mm, on the neck. Ten web attempts
    closed on air. Aiming at the handle centre instead grasped and lifted it on
    the first try (18:39, closure 31.0 mm on a 25.1 mm handle).

What this module answers
    "Which cells of the occupancy grid lie on a run that is at least ``min_width``
    thick?" It measures the cross-section the way a caliper would: along the
    object's main axis, in fixed bins, taking the perpendicular extent of each
    bin. It does **not** rank grasps and does not know about fingers; it hands
    back cells, and the caller decides what to do with them.

Why a profile rather than the distance transform
    The skeleton's distance transform already carries a local thickness, but it
    is a *local* radius on a thinned medial axis, and on this tool it reported
    34 mm where a caliper reads 13 mm — the medial axis of a tapered neck sits
    between shaft and handle and inherits the wider neighbourhood. The bin
    profile has no such coupling: each bin only sees points inside it.
"""

from __future__ import annotations

import math
from collections.abc import Iterable

Cell = tuple[int, int]

DEFAULT_BIN_M = 0.010
"""Bin length along the main axis.

Ten millimetres is a caliper on a hand tool: fine enough to separate a 60 mm
handle from the neck that precedes it, coarse enough that a 5 mm voxel grid puts
two rows in every bin. Smaller bins start reading the voxel quantisation as
shape.
"""

MIN_BIN_CELLS = 3
"""Cells a bin needs before its width is trusted.

One or two cells give a width of zero or one voxel whatever the object is; that
is the grid speaking, not the tool.
"""


def _principal_axis(points: list[tuple[float, float]]) -> tuple[float, float]:
    """Unit vector along the largest spread. Two-by-two eigenvector, closed form."""

    n = float(len(points))
    mx = sum(p[0] for p in points) / n
    my = sum(p[1] for p in points) / n
    sxx = sum((p[0] - mx) ** 2 for p in points) / n
    syy = sum((p[1] - my) ** 2 for p in points) / n
    sxy = sum((p[0] - mx) * (p[1] - my) for p in points) / n
    # Largest eigenvalue of [[sxx, sxy], [sxy, syy]].
    half = 0.5 * (sxx + syy)
    root = math.sqrt(max(0.0, 0.25 * (sxx - syy) ** 2 + sxy * sxy))
    lam = half + root
    vx, vy = (sxy, lam - sxx) if abs(sxy) > 1e-12 else (1.0, 0.0)
    norm = math.hypot(vx, vy)
    if norm < 1e-12:
        return (1.0, 0.0)
    return (vx / norm, vy / norm)


def profile(
    occupied: Iterable[Cell],
    *,
    voxel_m: float,
    bin_m: float = DEFAULT_BIN_M,
) -> tuple[list[tuple[float, float, list[Cell]]], tuple[float, float], tuple[float, float]]:
    """Cross-section per bin along the main axis.

    Returns ``(rows, centre_xy, axis)`` where each row is
    ``(axis_position_m, width_m, cells_in_bin)``. Positions are metres from the
    centroid along ``axis``; the caller can turn one back into a point with
    ``centre + position * axis``.
    """

    cells = list(occupied)
    if len(cells) < MIN_BIN_CELLS:
        return [], (0.0, 0.0), (1.0, 0.0)

    pts = [(cell[0] * voxel_m, cell[1] * voxel_m) for cell in cells]
    n = float(len(pts))
    cx = sum(p[0] for p in pts) / n
    cy = sum(p[1] for p in pts) / n
    axis = _principal_axis(pts)
    perp = (-axis[1], axis[0])

    binned: dict[int, list[tuple[float, Cell]]] = {}
    for cell, (px, py) in zip(cells, pts, strict=True):
        dx, dy = px - cx, py - cy
        along = dx * axis[0] + dy * axis[1]
        across = dx * perp[0] + dy * perp[1]
        binned.setdefault(int(math.floor(along / bin_m)), []).append((across, cell))

    rows: list[tuple[float, float, list[Cell]]] = []
    for index in sorted(binned):
        members = binned[index]
        if len(members) < MIN_BIN_CELLS:
            continue
        across = [value for value, _ in members]
        # One voxel of material still measures one voxel wide, not zero.
        width = (max(across) - min(across)) + voxel_m
        rows.append(((index + 0.5) * bin_m, width, [cell for _, cell in members]))
    return rows, (cx, cy), axis


def thick_run(
    occupied: Iterable[Cell],
    *,
    voxel_m: float,
    min_width_m: float,
    bin_m: float = DEFAULT_BIN_M,
) -> tuple[set[Cell], float, float] | None:
    """Longest unbroken run of bins at least ``min_width_m`` thick.

    Returns ``(cells, centre_position_m, median_width_m)`` or ``None`` when no
    bin reaches the floor — a tool that is thin everywhere has no handle to
    prefer, and this refuses rather than nominating the least-thin part of it.
    """

    rows, _centre, _axis = profile(occupied, voxel_m=voxel_m, bin_m=bin_m)
    fat = [row for row in rows if row[1] >= min_width_m]
    if not fat:
        return None

    best: list[tuple[float, float, list[Cell]]] = []
    current = [fat[0]]
    for previous, nxt in zip(fat, fat[1:], strict=False):
        if nxt[0] - previous[0] <= bin_m * 1.5:
            current.append(nxt)
        else:
            if len(current) > len(best):
                best = current
            current = [nxt]
    if len(current) > len(best):
        best = current

    cells: set[Cell] = set()
    for _pos, _width, members in best:
        cells.update(members)
    centre = sum(row[0] for row in best) / len(best)
    widths = sorted(row[1] for row in best)
    return cells, centre, widths[len(widths) // 2]
