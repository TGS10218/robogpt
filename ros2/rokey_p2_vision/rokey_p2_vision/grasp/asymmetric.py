"""Handle offset for asymmetric tools, then 180° diameters. ROS-free.

Junctions (T/Y) and thick-thin bars get a station ``HANDLE_INSET_M`` in from
the free end of the chosen handle. Symmetric bars keep the full antipodal
ranking. ``geometry.propose_grasps`` is the public entry.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Any

from . import antipodal as ANTI
from . import skeleton as SKEL

Cell = tuple[int, int]

FAT_HANDLE_LABELS = frozenset({"screwdriver"})
DEFAULT_DT_JUMP_M = 0.010
DEFAULT_GRIP_FLOOR_M = 0.0125
# Palm centre along a ~10 cm hand, measured on A1 overlays. Not 2× finger e.
HANDLE_INSET_M = 0.040
DEFAULT_HANDLE_INSET_M = HANDLE_INSET_M
DEFAULT_COM_WEIGHT = 0.7
DEFAULT_SYM_SCORE_MIN = 0.58
DEFAULT_COM_OFF_SCALE = 0.12
DEFAULT_DT_RANGE_SCALE = 0.027
CHAMFER_ORTHO = SKEL.CHAMFER_ORTHO


@dataclass(frozen=True)
class AsymPolicy:
    kind: str
    handle: tuple[Cell, ...]
    station: Cell | None
    distal: Cell | None
    dt_range_m: float
    jump_m: float
    com_off: float = 0.0
    sym_score: float = 0.0


def dt_diameter_m(units: int, voxel_m: float) -> float:
    return 2.0 * (units / float(CHAMFER_ORTHO)) * voxel_m


def _follow(skeleton: set[Cell], start: Cell, stop: set[Cell]) -> list[Cell]:
    path = [start]
    prev: Cell | None = None
    cur = start
    for _ in range(10000):
        nbrs = [n for n in SKEL._neighbors(skeleton, cur) if n != prev]
        if not nbrs:
            break
        if prev is not None and cur in stop and cur != start:
            break
        if len(nbrs) == 1:
            nxt = nbrs[0]
        else:
            into = [n for n in nbrs if n in stop]
            if into:
                path.append(into[0])
            break
        prev, cur = cur, nxt
        path.append(cur)
        if cur in stop and cur != start:
            break
    return path


def _unique_path(skeleton: set[Cell], a: Cell, b: Cell) -> list[Cell]:
    path = _follow(skeleton, a, {b})
    if path and path[-1] == b:
        return path
    return []


def _arm_stats(path: Sequence[Cell], distance: Any, voxel_m: float) -> tuple[float, float]:
    if not path:
        return 0.0, 0.0
    diams = [dt_diameter_m(int(distance.get(cell, 0)), voxel_m) for cell in path]
    return _arc_lengths(path, voxel_m)[-1], sum(diams) / float(len(diams))


def _path_jump(path: Sequence[Cell], distance: Any, voxel_m: float) -> tuple[float, int, float]:
    if len(path) < 2:
        return 0.0, 0, 0.0
    diams = [dt_diameter_m(int(distance.get(cell, 0)), voxel_m) for cell in path]
    jump = 0.0
    split_i = 1
    for i in range(1, len(diams)):
        delta = abs(diams[i] - diams[i - 1])
        if delta > jump:
            jump = delta
            split_i = i
    return jump, split_i, max(diams) - min(diams)


def _pick_handle(
    arms: Sequence[Sequence[Cell]],
    distance: Any,
    voxel_m: float,
    *,
    fat_handle: bool,
    grip_floor_m: float,
) -> tuple[Cell, ...]:
    scored: list[tuple[float, float, tuple[Cell, ...]]] = []
    for arm in arms:
        if len(arm) < 2:
            continue
        length, mean_d = _arm_stats(arm, distance, voxel_m)
        scored.append((length, mean_d, tuple(arm)))
    if not scored:
        return ()
    if fat_handle:
        thick = [item for item in scored if item[1] >= grip_floor_m]
        pool = thick or scored
        pool.sort(key=lambda item: (-item[1], -item[0]))
        return pool[0][2]
    graspable = [item for item in scored if item[1] >= grip_floor_m] or scored
    graspable.sort(key=lambda item: item[0] / max(item[1], voxel_m), reverse=True)
    return graspable[0][2]


def _arc_lengths(handle: Sequence[Cell], voxel_m: float) -> list[float]:
    """Metric distance along the endpoint-to-junction skeleton, not its chord."""
    if not handle:
        return []
    lengths = [0.0]
    for a, b in pairwise(handle):
        lengths.append(lengths[-1] + voxel_m * math.hypot(b[0] - a[0], b[1] - a[1]))
    return lengths


def _station_on_handle(
    handle: Sequence[Cell], inset_m: float, voxel_m: float, end_clearance_m: float = 0.0
) -> Cell | None:
    """Nearest metric station; never clamp an undersized handle onto its head.

    Half a diagonal voxel is the quantization bound for an 8-connected path.
    Keep that bound plus the caller's pad clearance before the junction.
    """
    if len(handle) < 2 or not math.isfinite(inset_m) or inset_m <= 0.0:
        return None
    lengths = _arc_lengths(handle, voxel_m)
    tolerance = math.sqrt(2.0) * voxel_m / 2.0
    if lengths[-1] <= inset_m + end_clearance_m + tolerance:
        return None
    idx = min(range(len(handle)), key=lambda i: abs(lengths[i] - inset_m))
    if idx == 0 or abs(lengths[idx] - inset_m) > tolerance:
        return None
    return handle[idx]


def _pca_axis(cells: Sequence[Cell]) -> tuple[tuple[float, float], tuple[float, float]]:
    n = float(len(cells))
    mx = sum(c[0] + 0.5 for c in cells) / n
    my = sum(c[1] + 0.5 for c in cells) / n
    sxx = syy = sxy = 0.0
    for x, y in cells:
        dx, dy = x + 0.5 - mx, y + 0.5 - my
        sxx += dx * dx
        syy += dy * dy
        sxy += dx * dy
    disc = max(0.0, (sxx - syy) ** 2 + 4.0 * sxy * sxy)
    lam = 0.5 * ((sxx + syy) + math.sqrt(disc))
    if abs(sxy) > 1e-9:
        vx, vy = lam - syy, sxy
    else:
        vx, vy = (1.0, 0.0) if sxx >= syy else (0.0, 1.0)
    norm = math.hypot(vx, vy) or 1.0
    return (mx, my), (vx / norm, vy / norm)


def com_off_d2(occupied: set[Cell] | frozenset[Cell]) -> float:
    """|t-0.5| of COM weighted by squared distance from PCA length-mid."""

    cells = list(occupied)
    if len(cells) < 2:
        return 0.0
    (cx, cy), (ux, uy) = _pca_axis(cells)
    projs = [((c[0] + 0.5) - cx) * ux + ((c[1] + 0.5) - cy) * uy for c in cells]
    pmin, pmax = min(projs), max(projs)
    span = pmax - pmin
    if span < 1e-9:
        return 0.0
    mid_p = 0.5 * (pmin + pmax)
    wsum = wx = wy = 0.0
    for cell, proj in zip(cells, projs, strict=True):
        weight = (proj - mid_p) ** 2
        wsum += weight
        wx += weight * (cell[0] + 0.5)
        wy += weight * (cell[1] + 0.5)
    if wsum <= 1e-12:
        t_d2 = (0.0 - pmin) / span
    else:
        wproj = (wx / wsum - cx) * ux + (wy / wsum - cy) * uy
        t_d2 = (wproj - pmin) / span
    return abs(t_d2 - 0.5)


def bar_sym_score(
    *,
    com_off: float,
    dt_range_m: float,
    com_weight: float,
    com_off_scale: float,
    dt_range_scale: float,
) -> float:
    com_n = com_off / com_off_scale if com_off_scale > 0.0 else 0.0
    dt_n = dt_range_m / dt_range_scale if dt_range_scale > 0.0 else 0.0
    return com_weight * com_n + (1.0 - com_weight) * dt_n


def classify_and_handle(
    occupied: set[Cell] | frozenset[Cell],
    *,
    voxel_m: float,
    dt_jump_m: float,
    handle_inset_m: float,
    grip_floor_m: float,
    fat_handle: bool,
    skeleton: set[Cell] | frozenset[Cell] | None = None,
    endpoints: set[Cell] | frozenset[Cell] = frozenset(),
    junctions: set[Cell] | frozenset[Cell] = frozenset(),
    distance: Any = None,
    com_weight: float = DEFAULT_COM_WEIGHT,
    sym_score_min: float = DEFAULT_SYM_SCORE_MIN,
    com_off_scale: float = DEFAULT_COM_OFF_SCALE,
    dt_range_scale: float = DEFAULT_DT_RANGE_SCALE,
    end_clearance_m: float = 0.0,
) -> AsymPolicy:
    del dt_jump_m  # kept on the signature; split uses max DT jump, not this floor
    if not occupied:
        return AsymPolicy("empty", (), None, None, 0.0, 0.0)
    if skeleton is None:
        skel_result = SKEL.skeletonize(set(occupied))
        skeleton = skel_result.skeleton
        endpoints = skel_result.endpoints
        junctions = skel_result.junctions
        distance = skel_result.distance
    skel_set = set(skeleton)
    end_set = set(endpoints)
    junc_set = set(junctions)
    com_off = com_off_d2(occupied)
    empty = AsymPolicy("symmetric", (), None, None, 0.0, 0.0, com_off, 0.0)
    if not skel_set or distance is None:
        return empty

    if junc_set:
        arms = [_follow(skel_set, end, junc_set) for end in end_set]
        handle = _pick_handle(
            arms, distance, voxel_m, fat_handle=fat_handle, grip_floor_m=grip_floor_m
        )
        station = _station_on_handle(handle, handle_inset_m, voxel_m, end_clearance_m)
        jump_m, _i, dt_range = _path_jump(handle, distance, voxel_m) if handle else (0.0, 0, 0.0)
        score = bar_sym_score(
            com_off=com_off,
            dt_range_m=dt_range,
            com_weight=com_weight,
            com_off_scale=com_off_scale,
            dt_range_scale=dt_range_scale,
        )
        return AsymPolicy(
            "asymm-fork",
            handle,
            station,
            handle[0] if handle else None,
            dt_range,
            jump_m,
            com_off,
            score,
        )

    if len(end_set) == 2:
        a, b = sorted(end_set)
        path = _unique_path(skel_set, a, b)
        if not path:
            path = _follow(skel_set, a, {b})
        jump_m, split_i, dt_range = _path_jump(path, distance, voxel_m)
        score = bar_sym_score(
            com_off=com_off,
            dt_range_m=dt_range,
            com_weight=com_weight,
            com_off_scale=com_off_scale,
            dt_range_scale=dt_range_scale,
        )
        if score >= sym_score_min:
            left, right = path[:split_i], path[split_i:]
            if not left:
                left = path[:1]
            if not right:
                right = path[-1:]
            handle = _pick_handle(
                [left, list(reversed(right))],
                distance,
                voxel_m,
                fat_handle=fat_handle,
                grip_floor_m=grip_floor_m,
            )
            station = _station_on_handle(handle, handle_inset_m, voxel_m, end_clearance_m)
            return AsymPolicy(
                "asymm-dt",
                handle,
                station,
                handle[0] if handle else None,
                dt_range,
                jump_m,
                com_off,
                score,
            )
        return AsymPolicy("symmetric", tuple(path), None, None, dt_range, jump_m, com_off, score)
    return empty


def _station_window(handle: Sequence[Cell], inset_m: float, voxel_m: float) -> set[Cell]:
    tolerance = math.sqrt(2.0) * voxel_m / 2.0
    return {
        cell
        for cell, length in zip(handle, _arc_lengths(handle, voxel_m), strict=True)
        if abs(length - inset_m) <= tolerance
    }


def _center_on_station(
    center: tuple[float, float], handle: Sequence[Cell], inset_m: float, voxel_m: float
) -> bool:
    """The contact midpoint, as well as the ray seed, must stay at the station."""
    lengths = _arc_lengths(handle, voxel_m)
    nearest = (math.inf, 0.0)
    for i, (a, b) in enumerate(pairwise(handle)):
        ax, ay = (a[0] + 0.5) * voxel_m, (a[1] + 0.5) * voxel_m
        dx, dy = (b[0] - a[0]) * voxel_m, (b[1] - a[1]) * voxel_m
        norm2 = dx * dx + dy * dy
        if norm2 <= 0.0:
            continue
        t = max(0.0, min(1.0, ((center[0] - ax) * dx + (center[1] - ay) * dy) / norm2))
        distance = math.hypot(center[0] - ax - t * dx, center[1] - ay - t * dy)
        if distance < nearest[0]:
            nearest = (distance, lengths[i] + t * math.sqrt(norm2))
    tolerance = math.sqrt(2.0) * voxel_m / 2.0
    return nearest[0] <= tolerance and abs(nearest[1] - inset_m) <= tolerance


def _handle_tangent(handle: Sequence[Cell]) -> tuple[float, float] | None:
    if len(handle) < 2:
        return None
    dx = float(handle[-1][0] - handle[0][0])
    dy = float(handle[-1][1] - handle[0][1])
    norm = math.hypot(dx, dy)
    if norm <= 1e-9:
        return None
    return (dx / norm, dy / norm)


def _along_handle(theta: float, tangent: tuple[float, float] | None) -> float:
    """0 = diameter ⟂ handle (wanted). 1 = diameter along handle."""

    if tangent is None:
        return 0.0
    ux, uy = math.cos(theta), math.sin(theta)
    return abs(ux * tangent[0] + uy * tangent[1])


def _fits_local_dt(grasp: Any, distance: Any, voxel_m: float) -> bool:
    local = dt_diameter_m(int(distance.get(grasp.cell, 0)), voxel_m)
    if local <= voxel_m:
        return True
    return grasp.width_m <= local * 1.5 + voxel_m


def search_asymmetric(
    occupied: set[Cell] | frozenset[Cell],
    *,
    voxel_m: float,
    max_aperture_m: float,
    dt_jump_m: float = DEFAULT_DT_JUMP_M,
    handle_inset_m: float | None = None,
    grip_floor_m: float = DEFAULT_GRIP_FLOOR_M,
    fat_handle: bool = False,
    skeleton: set[Cell] | frozenset[Cell] | None = None,
    endpoints: set[Cell] | frozenset[Cell] = frozenset(),
    junctions: set[Cell] | frozenset[Cell] = frozenset(),
    distance: Any = None,
    com_weight: float = DEFAULT_COM_WEIGHT,
    sym_score_min: float = DEFAULT_SYM_SCORE_MIN,
    com_off_scale: float = DEFAULT_COM_OFF_SCALE,
    dt_range_scale: float = DEFAULT_DT_RANGE_SCALE,
    end_clearance_m: float = 0.0,
    max_keep: int | None = ANTI.MAX_KEEP,
) -> tuple[AsymPolicy, list[ANTI.AntipodalGrasp]]:
    if handle_inset_m is None:
        handle_inset_m = HANDLE_INSET_M
    if skeleton is None:
        skel_result = SKEL.skeletonize(set(occupied))
        skeleton = skel_result.skeleton
        endpoints = skel_result.endpoints
        junctions = skel_result.junctions
        distance = skel_result.distance
    policy = classify_and_handle(
        occupied,
        voxel_m=voxel_m,
        dt_jump_m=dt_jump_m,
        handle_inset_m=handle_inset_m,
        grip_floor_m=grip_floor_m,
        fat_handle=fat_handle,
        skeleton=skeleton,
        endpoints=endpoints,
        junctions=junctions,
        distance=distance,
        com_weight=com_weight,
        sym_score_min=sym_score_min,
        com_off_scale=com_off_scale,
        dt_range_scale=dt_range_scale,
        end_clearance_m=end_clearance_m,
    )
    if policy.kind == "symmetric":
        grasps = ANTI.search_antipodal(
            occupied,
            voxel_m=voxel_m,
            max_aperture_m=max_aperture_m,
            skeleton=skeleton,
            endpoints=endpoints,
            distance=distance,
            max_keep=max_keep,
        )
        return policy, grasps

    # An asymmetric tool without a valid handle/station is a refusal, not a bar.
    if policy.station is None or not policy.handle:
        return policy, []

    sx = (policy.station[0] + 0.5) * voxel_m
    sy = (policy.station[1] + 0.5) * voxel_m
    span = max(_arc_lengths(policy.handle, voxel_m)[-1], voxel_m)
    idx = policy.handle.index(policy.station)
    tangent = _handle_tangent(policy.handle[max(0, idx - 1) : idx + 2])
    window = _station_window(policy.handle, handle_inset_m, voxel_m)
    if not window:
        return policy, []
    grasps = ANTI.search_antipodal(
        occupied,
        voxel_m=voxel_m,
        max_aperture_m=max_aperture_m,
        skeleton=window,
        endpoints=frozenset(),
        distance=distance,
        min_dt=0,
        max_keep=None,
    )
    rescored: list[ANTI.AntipodalGrasp] = []
    for grasp in grasps:
        along = _along_handle(grasp.theta, tangent)
        if (
            grasp.cell not in window
            or not _center_on_station(grasp.center, policy.handle, handle_inset_m, voxel_m)
            or not _fits_local_dt(grasp, distance, voxel_m)
            or along > 0.5
        ):
            continue
        dist = math.hypot(grasp.center[0] - sx, grasp.center[1] - sy)
        station_prox = max(0.0, 1.0 - dist / span)
        quality = (
            0.45 * grasp.balance + 0.35 * grasp.width_margin + 0.20 * station_prox - 0.15 * along
        )
        rescored.append(
            ANTI.AntipodalGrasp(
                cell=grasp.cell,
                theta=grasp.theta,
                width_m=grasp.width_m,
                d1_m=grasp.d1_m,
                d2_m=grasp.d2_m,
                c1=grasp.c1,
                c2=grasp.c2,
                center=grasp.center,
                balance=grasp.balance,
                width_margin=grasp.width_margin,
                com_prox=station_prox,
                quality=quality,
            )
        )
    rescored.sort(key=lambda item: (-item.quality, item.width_m, -item.balance))
    return policy, rescored if max_keep is None else rescored[:max_keep]
