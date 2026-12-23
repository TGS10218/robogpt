"""180° occupancy diameters through skeleton cells. ROS-free.

A grasp is the chord that hits occupancy both ways from a skeleton cell.
``geometry.py`` turns the 2D chord into a camera-frame hypothesis.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

from . import skeleton as SKEL

ANGLE_STEP_DEG = 10.0
RAY_STEP_CELLS = 0.2
MAX_RAY_CELLS = 48.0
BALANCE_MIN = 0.55
MAX_KEEP = 32
CHAMFER_ORTHO = SKEL.CHAMFER_ORTHO

Cell = tuple[int, int]


@dataclass(frozen=True)
class AntipodalGrasp:
    cell: Cell
    theta: float
    width_m: float
    d1_m: float
    d2_m: float
    c1: tuple[float, float]
    c2: tuple[float, float]
    center: tuple[float, float]
    balance: float
    width_margin: float
    com_prox: float
    quality: float


def _in_occupied(occupied: set[Cell] | frozenset[Cell], x: float, y: float) -> bool:
    return (math.floor(x), math.floor(y)) in occupied


def ray_exit(
    occupied: set[Cell] | frozenset[Cell],
    origin: tuple[float, float],
    direction: tuple[float, float],
) -> tuple[tuple[float, float], float] | None:
    """Walk from cell-centre coords until occupancy ends. Contact = last inside."""

    ox, oy = origin
    dx, dy = direction
    if not _in_occupied(occupied, ox, oy):
        return None
    prev = (ox, oy)
    dist = 0.0
    t = 0.0
    while t < MAX_RAY_CELLS:
        t += RAY_STEP_CELLS
        x = ox + dx * t
        y = oy + dy * t
        if not _in_occupied(occupied, x, y):
            if dist < RAY_STEP_CELLS * 0.5:
                return None
            return prev, dist
        prev = (x, y)
        dist = t
    return None


def _com_and_span(
    occupied: set[Cell] | frozenset[Cell], voxel_m: float
) -> tuple[tuple[float, float], float]:
    n = float(len(occupied))
    mx = sum((c[0] + 0.5) for c in occupied) / n
    my = sum((c[1] + 0.5) for c in occupied) / n
    span = 0.0
    for ix, iy in occupied:
        dist = math.hypot((ix + 0.5) - mx, (iy + 0.5) - my)
        if dist > span:
            span = dist
    return ((mx * voxel_m, my * voxel_m), max(span * voxel_m, voxel_m))


def _outward_clear(
    occupied: set[Cell] | frozenset[Cell],
    contact: tuple[float, float],
    direction: tuple[float, float],
) -> bool:
    x = contact[0] + direction[0] * 0.75
    y = contact[1] + direction[1] * 0.75
    return not _in_occupied(occupied, x, y)


def search_antipodal(
    occupied: set[Cell] | frozenset[Cell],
    *,
    voxel_m: float,
    max_aperture_m: float,
    skeleton: set[Cell] | frozenset[Cell] | None = None,
    endpoints: set[Cell] | frozenset[Cell] = frozenset(),
    distance: Mapping[Cell, int] | None = None,
    min_dt: int | None = None,
    max_keep: int | None = MAX_KEEP,
) -> list[AntipodalGrasp]:
    """Every skeleton (or interior) cell × 180° diameters. Rank by quality."""

    if not occupied:
        return []
    if skeleton is None:
        skel_result = SKEL.skeletonize(set(occupied))
        skeleton = skel_result.skeleton
        endpoints = skel_result.endpoints
        distance = skel_result.distance
    if distance is None:
        distance = SKEL.chamfer_dt(set(occupied))
    if min_dt is None:
        min_dt = CHAMFER_ORTHO * 2
    if not skeleton:
        # Compact disks can thin to nothing. Fall back to chamfer interior.
        skeleton = {cell for cell, value in distance.items() if value >= min_dt}
        if not skeleton:
            skeleton = set(occupied)
        endpoints = frozenset()
    centers = [
        cell
        for cell in skeleton
        if cell not in endpoints and (distance is None or distance.get(cell, 0) >= min_dt)
    ]
    if not centers:
        centers = [cell for cell in skeleton if cell not in endpoints] or list(skeleton)
    com_xy, span = _com_and_span(occupied, voxel_m)
    found: list[AntipodalGrasp] = []
    seen: set[tuple[int, int, int]] = set()
    n_angles = int(round(180.0 / ANGLE_STEP_DEG))
    for cell in centers:
        ox = cell[0] + 0.5
        oy = cell[1] + 0.5
        for k in range(n_angles):
            theta = math.radians(k * ANGLE_STEP_DEG)
            ux, uy = math.cos(theta), math.sin(theta)
            hit1 = ray_exit(occupied, (ox, oy), (ux, uy))
            hit2 = ray_exit(occupied, (ox, oy), (-ux, -uy))
            if hit1 is None or hit2 is None:
                continue
            p1, d1 = hit1
            p2, d2 = hit2
            if d1 <= 0.0 or d2 <= 0.0:
                continue
            balance = min(d1, d2) / max(d1, d2)
            if balance < BALANCE_MIN:
                continue
            width_m = (d1 + d2) * voxel_m
            if width_m <= voxel_m or width_m > max_aperture_m:
                continue
            if not _outward_clear(occupied, p1, (ux, uy)) or not _outward_clear(
                occupied, p2, (-ux, -uy)
            ):
                continue
            c1 = (p1[0] * voxel_m, p1[1] * voxel_m)
            c2 = (p2[0] * voxel_m, p2[1] * voxel_m)
            center = ((c1[0] + c2[0]) * 0.5, (c1[1] + c2[1]) * 0.5)
            width_margin = 1.0 - width_m / max_aperture_m
            dist_com = math.hypot(center[0] - com_xy[0], center[1] - com_xy[1])
            com_prox = max(0.0, 1.0 - dist_com / span)
            quality = 0.45 * balance + 0.35 * width_margin + 0.20 * com_prox
            key = (round(center[0] * 1000.0), round(center[1] * 1000.0), round(math.degrees(theta)))
            if key in seen:
                continue
            seen.add(key)
            found.append(
                AntipodalGrasp(
                    cell=cell,
                    theta=theta,
                    width_m=width_m,
                    d1_m=d1 * voxel_m,
                    d2_m=d2 * voxel_m,
                    c1=c1,
                    c2=c2,
                    center=center,
                    balance=balance,
                    width_margin=width_margin,
                    com_prox=com_prox,
                    quality=quality,
                )
            )
    found.sort(key=lambda item: (-item.quality, item.width_m, -item.balance))
    # Policy scoring and physical clearance must run before a caller's top-K.
    return found if max_keep is None else found[:max_keep]
