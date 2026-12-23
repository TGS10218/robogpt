#!/usr/bin/env python3
"""Antipodal + handle-offset for asymmetric tools. Not production.

``geometry.py`` 와 ``scripts/grasp_antipodal_from_bag.py`` 는 바꾸지 않는다.
닫힘은 기본이 기존 180° 직경 검색이다. ``--contact inscribed`` 는 픽셀
feature transform. ``--contact segment`` 는 occupancy 윤곽을 RDP 선으로
묶은 뒤, 최근접 선분의 수선 방향으로 내원 접점을 잡는다. 대칭 막대는 그
순위를 그대로 쓴다. 비대칭은 손잡이 끝에서 40 mm 안쪽으로 역을 옮긴 뒤 그
근처만 검색한다. 생산 ``propose_grasps`` 와 같은 값이다.

CI 에 bag 이 없다. 합성 occupancy 는
``tests/test_grasp_asymmetric_from_bag.py``.

사용::

    python3 scripts/grasp_asymmetric_from_bag.py \\
      --bag ~/rokey_bags/rokey_p2_phase15_tools_A1_20260903_2025 \\
      --golden tests/fixtures/golden \\
      --depth-scale 0.001 \\
      --handle-inset-m 0.040 \\
      --com-weight 0.7 \\
      --sym-score-min 0.58 \\
      --out /tmp/grasp-asymm-a1

PNG 는 git 에 넣지 않는다.
"""

from __future__ import annotations

import argparse
import importlib.util
import math
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
FAT_HANDLE_LABELS = frozenset({"screwdriver"})
DEFAULT_DT_JUMP_M = 0.010
DEFAULT_GRIP_FLOOR_M = 0.0125
# Distal → palm center along the handle. A1 overlay pick; not 2e.
DEFAULT_HANDLE_INSET_M = 0.040
# A1 sweep: fork always asymm; bar score w*off_d2_norm+(1-w)*dt_range_norm.
# w>=0.55 splits monkeyspanner-labeled wrench (sym) from hammer/pliers.
DEFAULT_COM_WEIGHT = 0.7
DEFAULT_SYM_SCORE_MIN = 0.58
DEFAULT_COM_OFF_SCALE = 0.12
DEFAULT_DT_RANGE_SCALE = 0.027
CONTACT_ANTIPODAL = "antipodal"
CONTACT_INSCRIBED = "inscribed"
CONTACT_SEGMENT = "segment"
DEFAULT_RDP_M = 0.010
LOOP_LIME = (90, 230, 80)
HANDLE_ORANGE = (255, 140, 40)
STATION_MAGENTA = (255, 40, 200)
MAX_DRAW = 8


def _load_anti() -> Any:
    path = ROOT / "scripts" / "grasp_antipodal_from_bag.py"
    name = "rokey_grasp_antipodal_from_bag"
    loaded = sys.modules.get(name)
    if loaded is not None:
        return loaded
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load grasp_antipodal_from_bag")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


ANTI = _load_anti()
SKEL = ANTI.SKEL
CELL_PX = SKEL.CELL_PX
CHAMFER_ORTHO = SKEL.CHAMFER_ORTHO
Cell = tuple[int, int]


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
    return float(len(path)), sum(diams) / float(len(diams))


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


def _station_on_handle(handle: Sequence[Cell], inset_cells: int) -> Cell | None:
    if not handle:
        return None
    idx = min(max(inset_cells, 1), len(handle) - 1)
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
) -> AsymPolicy:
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
    inset_cells = max(1, int(round(handle_inset_m / voxel_m)))
    com_off = com_off_d2(occupied)
    empty = AsymPolicy("symmetric", (), None, None, 0.0, 0.0, com_off, 0.0)
    if not skel_set or distance is None:
        return empty

    if junc_set:
        arms = [_follow(skel_set, end, junc_set) for end in end_set]
        handle = _pick_handle(
            arms, distance, voxel_m, fat_handle=fat_handle, grip_floor_m=grip_floor_m
        )
        station = _station_on_handle(handle, inset_cells)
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
            station = _station_on_handle(handle, inset_cells)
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


def _station_window(handle: Sequence[Cell], station: Cell, half: int) -> set[Cell]:
    if station not in handle:
        return {station}
    idx = list(handle).index(station)
    lo = max(1, idx - half)
    hi = min(len(handle), idx + half + 1)
    return set(handle[lo:hi]) or {station}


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


def _climb_dt(
    cell: Cell, occupied: set[Cell] | frozenset[Cell], distance: Mapping[Cell, int]
) -> Cell:
    best = cell
    best_d = int(distance.get(cell, 0))
    for _ in range(3):
        improved = False
        bx, by = best
        for dx, dy in SKEL.N8:
            nbr = (bx + dx, by + dy)
            if nbr not in occupied:
                continue
            value = int(distance.get(nbr, 0))
            if value > best_d:
                best, best_d, improved = nbr, value, True
        if not improved:
            break
    return best


def inscribed_grasp_at(
    occupied: set[Cell] | frozenset[Cell],
    cell: Cell,
    *,
    feature: Mapping[Cell, Cell],
    voxel_m: float,
    max_aperture_m: float,
) -> Any | None:
    """Diameter along nearest-background direction. None if not a two-sided grip."""

    site = feature.get(cell)
    if site is None:
        return None
    ox, oy = cell[0] + 0.5, cell[1] + 0.5
    dx = (site[0] + 0.5) - ox
    dy = (site[1] + 0.5) - oy
    norm = math.hypot(dx, dy)
    if norm <= 1e-9:
        return None
    ux, uy = dx / norm, dy / norm
    hit1 = ANTI.ray_exit(occupied, (ox, oy), (ux, uy))
    hit2 = ANTI.ray_exit(occupied, (ox, oy), (-ux, -uy))
    if hit1 is None or hit2 is None:
        return None
    p1, d1 = hit1
    p2, d2 = hit2
    if d1 <= 0.0 or d2 <= 0.0:
        return None
    width_m = (d1 + d2) * voxel_m
    if width_m <= voxel_m or width_m > max_aperture_m:
        return None
    if not ANTI._outward_clear(occupied, p1, (ux, uy)) or not ANTI._outward_clear(
        occupied, p2, (-ux, -uy)
    ):
        return None
    balance = min(d1, d2) / max(d1, d2)
    theta = math.atan2(uy, ux) % math.pi
    c1 = (p1[0] * voxel_m, p1[1] * voxel_m)
    c2 = (p2[0] * voxel_m, p2[1] * voxel_m)
    center = ((c1[0] + c2[0]) * 0.5, (c1[1] + c2[1]) * 0.5)
    return ANTI.AntipodalGrasp(
        cell=cell,
        theta=theta,
        width_m=width_m,
        d1_m=d1 * voxel_m,
        d2_m=d2 * voxel_m,
        c1=c1,
        c2=c2,
        center=center,
        balance=balance,
        width_margin=1.0 - width_m / max_aperture_m,
        com_prox=0.0,
        quality=0.0,
    )


def _load_geo() -> Any:
    name = "rokey_p2_vision.grasp.geometry"
    loaded = sys.modules.get(name)
    if loaded is not None:
        return loaded
    vis = ROOT / "ros2" / "rokey_p2_vision"
    vis_s = str(vis)
    if vis_s not in sys.path:
        sys.path.insert(0, vis_s)
    from rokey_p2_vision.grasp import geometry as geo

    return geo


def simplified_boundary_m(
    occupied: set[Cell] | frozenset[Cell], *, voxel_m: float, rdp_m: float
) -> list[tuple[float, float]]:
    """Outer occupancy loop in metres, voxel stairs collapsed by RDP."""

    if not occupied:
        return []
    geo = _load_geo()
    saved = geo.VOXEL_LEAF_M
    geo.VOXEL_LEAF_M = voxel_m
    try:
        loops = geo._occupancy_loops(set(occupied))
        if not loops:
            return []
        outer = max(loops, key=lambda loop: abs(geo._shoelace(loop)))
        outer = geo._simplify_collinear(outer)
        outer = geo._simplify_rdp(outer, rdp_m)
        outer = geo._simplify_collinear(outer)
        return outer
    finally:
        geo.VOXEL_LEAF_M = saved


def _ray_hit_loop(
    ox: float,
    oy: float,
    ux: float,
    uy: float,
    loop: Sequence[tuple[float, float]],
) -> tuple[tuple[float, float], float] | None:
    best: tuple[tuple[float, float], float] | None = None
    n = len(loop)
    for i in range(n):
        ax, ay = loop[i]
        bx, by = loop[(i + 1) % n]
        wx, wy = bx - ax, by - ay
        det = ux * wy - uy * wx
        if abs(det) < 1e-18:
            continue
        t = ((ax - ox) * wy - (ay - oy) * wx) / det
        s = ((ax - ox) * uy - (ay - oy) * ux) / det
        if t <= 1e-6 or s < -1e-6 or s > 1.0 + 1e-6:
            continue
        if best is None or t < best[1]:
            best = ((ox + t * ux, oy + t * uy), t)
    return best


def _nearest_foot(
    px: float, py: float, loop: Sequence[tuple[float, float]]
) -> tuple[float, float] | None:
    best: tuple[float, tuple[float, float]] | None = None
    n = len(loop)
    for i in range(n):
        ax, ay = loop[i]
        bx, by = loop[(i + 1) % n]
        dx, dy = bx - ax, by - ay
        length2 = dx * dx + dy * dy
        if length2 < 1e-18:
            fx, fy = ax, ay
        else:
            t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length2))
            fx, fy = ax + t * dx, ay + t * dy
        dist = math.hypot(px - fx, py - fy)
        if best is None or dist < best[0]:
            best = (dist, (fx, fy))
    return None if best is None else best[1]


def segment_grasp_at(
    occupied: set[Cell] | frozenset[Cell],
    cell: Cell,
    *,
    loop: Sequence[tuple[float, float]],
    voxel_m: float,
    max_aperture_m: float,
) -> Any | None:
    """Inscribed contacts along the nearest RDP-edge normal."""

    if len(loop) < 3:
        return None
    ox = (cell[0] + 0.5) * voxel_m
    oy = (cell[1] + 0.5) * voxel_m
    foot = _nearest_foot(ox, oy, loop)
    if foot is None:
        return None
    dx, dy = foot[0] - ox, foot[1] - oy
    norm = math.hypot(dx, dy)
    if norm <= 1e-9:
        return None
    ux, uy = dx / norm, dy / norm
    hit1 = _ray_hit_loop(ox, oy, ux, uy, loop)
    hit2 = _ray_hit_loop(ox, oy, -ux, -uy, loop)
    if hit1 is None or hit2 is None:
        return None
    p1, d1 = hit1
    p2, d2 = hit2
    if d1 <= 0.0 or d2 <= 0.0:
        return None
    width_m = d1 + d2
    if width_m <= voxel_m or width_m > max_aperture_m:
        return None
    p1c = (p1[0] / voxel_m, p1[1] / voxel_m)
    p2c = (p2[0] / voxel_m, p2[1] / voxel_m)
    if not ANTI._outward_clear(occupied, p1c, (ux, uy)) or not ANTI._outward_clear(
        occupied, p2c, (-ux, -uy)
    ):
        return None
    balance = min(d1, d2) / max(d1, d2)
    theta = math.atan2(uy, ux) % math.pi
    center = ((p1[0] + p2[0]) * 0.5, (p1[1] + p2[1]) * 0.5)
    return ANTI.AntipodalGrasp(
        cell=cell,
        theta=theta,
        width_m=width_m,
        d1_m=d1,
        d2_m=d2,
        c1=p1,
        c2=p2,
        center=center,
        balance=balance,
        width_margin=1.0 - width_m / max_aperture_m,
        com_prox=0.0,
        quality=0.0,
    )


def _inscribed_seeds(
    policy: AsymPolicy,
    skeleton: set[Cell] | frozenset[Cell],
    endpoints: set[Cell] | frozenset[Cell],
    half: int,
) -> list[Cell]:
    if policy.kind != "symmetric" and policy.handle and policy.station is not None:
        return list(_station_window(policy.handle, policy.station, half))
    seeds = [cell for cell in skeleton if cell not in endpoints]
    return seeds or list(skeleton)


def rank_inscribed(
    occupied: set[Cell] | frozenset[Cell],
    *,
    policy: AsymPolicy,
    voxel_m: float,
    max_aperture_m: float,
    skeleton: set[Cell] | frozenset[Cell],
    endpoints: set[Cell] | frozenset[Cell],
    distance: Mapping[Cell, int],
    feature: Mapping[Cell, Cell] | None = None,
    loop: Sequence[tuple[float, float]] | None = None,
) -> list[Any]:
    if policy.kind == "symmetric" or policy.station is None or not policy.handle:
        (sx, sy), span = ANTI._com_and_span(occupied, voxel_m)
        tangent = _handle_tangent(policy.handle) if policy.handle else None
        halves: tuple[int, ...] = (max(len(skeleton), 1),)
    else:
        sx = (policy.station[0] + 0.5) * voxel_m
        sy = (policy.station[1] + 0.5) * voxel_m
        span = max(len(policy.handle) * voxel_m, voxel_m)
        tangent = _handle_tangent(policy.handle)
        halves = (1, 2, 4, 8, max(len(policy.handle), 1))
    last: list[Any] = []
    for half in halves:
        found: list[Any] = []
        seen: set[Cell] = set()
        for seed in _inscribed_seeds(policy, skeleton, endpoints, half):
            cell = _climb_dt(seed, occupied, distance)
            if cell in seen:
                continue
            seen.add(cell)
            if loop is not None:
                grasp = segment_grasp_at(
                    occupied,
                    cell,
                    loop=loop,
                    voxel_m=voxel_m,
                    max_aperture_m=max_aperture_m,
                )
            elif feature is not None:
                grasp = inscribed_grasp_at(
                    occupied,
                    cell,
                    feature=feature,
                    voxel_m=voxel_m,
                    max_aperture_m=max_aperture_m,
                )
            else:
                grasp = None
            if grasp is None:
                continue
            dist = math.hypot(grasp.center[0] - sx, grasp.center[1] - sy)
            prox = max(0.0, 1.0 - dist / span)
            along = _along_handle(grasp.theta, tangent)
            dt_n = min(1.0, int(distance.get(cell, 0)) / float(SKEL.CHAMFER_ORTHO * 8))
            quality = 0.50 * dt_n + 0.30 * grasp.width_margin + 0.20 * prox - 0.20 * along
            found.append(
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
                    com_prox=prox,
                    quality=quality,
                )
            )
        found.sort(
            key=lambda item: (
                -int(distance.get(item.cell, 0)),
                -item.balance,
                -item.quality,
                item.width_m,
            )
        )
        last = found
        if found:
            return found[: ANTI.MAX_KEEP]
    return last[: ANTI.MAX_KEEP]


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
    contact: str = CONTACT_ANTIPODAL,
    rdp_m: float = DEFAULT_RDP_M,
) -> tuple[AsymPolicy, list[Any]]:
    if handle_inset_m is None:
        handle_inset_m = DEFAULT_HANDLE_INSET_M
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
    )
    if contact == CONTACT_INSCRIBED:
        _dt, feature = SKEL.chamfer_feature_transform(set(occupied))
        dist_map = distance if distance is not None else _dt
        grasps = rank_inscribed(
            occupied,
            policy=policy,
            voxel_m=voxel_m,
            max_aperture_m=max_aperture_m,
            skeleton=skeleton,
            endpoints=endpoints,
            distance=dist_map,
            feature=feature,
        )
        return policy, grasps
    if contact == CONTACT_SEGMENT:
        loop = simplified_boundary_m(occupied, voxel_m=voxel_m, rdp_m=rdp_m)
        dist_map = distance if distance is not None else SKEL.chamfer_dt(set(occupied))
        grasps = rank_inscribed(
            occupied,
            policy=policy,
            voxel_m=voxel_m,
            max_aperture_m=max_aperture_m,
            skeleton=skeleton,
            endpoints=endpoints,
            distance=dist_map,
            loop=loop,
        )
        return policy, grasps
    if policy.kind == "symmetric" or policy.station is None or not policy.handle:
        grasps = ANTI.search_antipodal(
            occupied,
            voxel_m=voxel_m,
            max_aperture_m=max_aperture_m,
            skeleton=skeleton,
            endpoints=endpoints,
            distance=distance,
        )
        return policy, grasps

    sx = (policy.station[0] + 0.5) * voxel_m
    sy = (policy.station[1] + 0.5) * voxel_m
    span = max(len(policy.handle) * voxel_m, voxel_m)
    tangent = _handle_tangent(policy.handle)
    last: list[Any] = []
    for half in (1, 2, 4, 8, max(len(policy.handle), 1)):
        window = _station_window(policy.handle, policy.station, half)
        grasps = ANTI.search_antipodal(
            occupied,
            voxel_m=voxel_m,
            max_aperture_m=max_aperture_m,
            skeleton=window,
            endpoints=frozenset(),
            distance=distance,
            min_dt=0,
        )
        filtered = [
            grasp
            for grasp in grasps
            if _fits_local_dt(grasp, distance, voxel_m)
            and _along_handle(grasp.theta, tangent) <= 0.5
        ]
        if not filtered:
            filtered = [grasp for grasp in grasps if _fits_local_dt(grasp, distance, voxel_m)]
        if not filtered:
            filtered = list(grasps)
        rescored = []
        for grasp in filtered:
            dist = math.hypot(grasp.center[0] - sx, grasp.center[1] - sy)
            station_prox = max(0.0, 1.0 - dist / span)
            along = _along_handle(grasp.theta, tangent)
            quality = (
                0.45 * grasp.balance
                + 0.35 * grasp.width_margin
                + 0.20 * station_prox
                - 0.15 * along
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
        last = rescored
        if rescored:
            return policy, rescored[: ANTI.MAX_KEEP]
    return policy, last[: ANTI.MAX_KEEP]


def overlay_policy(
    rgb: bytearray,
    *,
    width: int,
    height: int,
    occupied: set[Cell] | frozenset[Cell],
    policy: AsymPolicy,
    voxel_m: float,
) -> None:
    if not occupied:
        return
    xs = [c[0] for c in occupied]
    ys = [c[1] for c in occupied]
    x0, y0 = min(xs) - 1, min(ys) - 1

    def cell_px(ix: int, iy: int) -> tuple[int, int]:
        return (
            int(round((ix + 0.5 - x0) * CELL_PX)),
            int(round((iy + 0.5 - y0) * CELL_PX)),
        )

    for ix, iy in policy.handle:
        px, py = cell_px(ix, iy)
        for dy in range(-1, 2):
            for dx in range(-1, 2):
                SKEL._put(rgb, width, height, px + dx, py + dy, HANDLE_ORANGE)
    if policy.station is None:
        return
    mx, my = cell_px(*policy.station)
    ANTI._stamp_px(rgb, width, height, mx, my, STATION_MAGENTA, 3)


def overlay_loop(
    rgb: bytearray,
    *,
    width: int,
    height: int,
    occupied: set[Cell] | frozenset[Cell],
    loop: Sequence[tuple[float, float]],
    voxel_m: float,
) -> None:
    if not occupied or len(loop) < 2:
        return
    xs = [c[0] for c in occupied]
    ys = [c[1] for c in occupied]
    x0, y0 = min(xs) - 1, min(ys) - 1

    def to_px(x_m: float, y_m: float) -> tuple[int, int]:
        return (
            int(round((x_m / voxel_m - x0) * CELL_PX)),
            int(round((y_m / voxel_m - y0) * CELL_PX)),
        )

    n = len(loop)
    for i in range(n):
        x0p, y0p = to_px(*loop[i])
        x1p, y1p = to_px(*loop[(i + 1) % n])
        ANTI._line(rgb, width, height, x0p, y0p, x1p, y1p, LOOP_LIME)


def format_policy_line(policy: AsymPolicy, voxel_m: float) -> str:
    station = policy.station if policy.station is not None else "-"
    distal = policy.distal if policy.distal is not None else "-"
    inset = 0.0
    if policy.station is not None and policy.distal is not None:
        inset = math.hypot(
            (policy.station[0] - policy.distal[0]) * voxel_m,
            (policy.station[1] - policy.distal[1]) * voxel_m,
        )
    return (
        f"    policy {policy.kind} handle={len(policy.handle)} "
        f"distal={distal} station={station} inset_m={inset:.4f} "
        f"dt_range_mm={policy.dt_range_m * 1000.0:.1f} "
        f"com_off={policy.com_off:.3f} score={policy.sym_score:.3f}"
    )


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bag", type=Path, required=True)
    parser.add_argument("--golden", type=Path, required=True)
    parser.add_argument("--depth-scale", type=float, required=True)
    parser.add_argument("--label", default="")
    parser.add_argument("--detection-id", default="")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--no-table-remove", action="store_true")
    parser.add_argument("--voxel-m", type=float, default=None)
    parser.add_argument(
        "--occupancy-fill",
        choices=("holes", "close1"),
        default="holes",
    )
    parser.add_argument("--dt-jump-m", type=float, default=DEFAULT_DT_JUMP_M)
    parser.add_argument("--handle-inset-m", type=float, default=DEFAULT_HANDLE_INSET_M)
    parser.add_argument("--grip-floor-m", type=float, default=DEFAULT_GRIP_FLOOR_M)
    parser.add_argument("--com-weight", type=float, default=DEFAULT_COM_WEIGHT)
    parser.add_argument("--sym-score-min", type=float, default=DEFAULT_SYM_SCORE_MIN)
    parser.add_argument("--com-off-scale", type=float, default=DEFAULT_COM_OFF_SCALE)
    parser.add_argument("--dt-range-scale", type=float, default=DEFAULT_DT_RANGE_SCALE)
    parser.add_argument(
        "--contact",
        choices=(CONTACT_ANTIPODAL, CONTACT_INSCRIBED, CONTACT_SEGMENT),
        default=CONTACT_ANTIPODAL,
        help="antipodal=180° 현. inscribed=픽셀 내원. segment=RDP 선분 내원.",
    )
    parser.add_argument("--rdp-m", type=float, default=DEFAULT_RDP_M)
    return parser.parse_args(argv)


def _load_bag() -> Any:
    return ANTI._load_bag()


def load_occupancy_frames(
    args: argparse.Namespace, *, need_color: bool | None = None
) -> tuple[Any, float, float, list[dict[str, Any]]]:
    bag = _load_bag()
    scale = bag.require_depth_scale(args.depth_scale)
    voxel_m = bag.TABLE_VOXEL_M if args.voxel_m is None else args.voxel_m
    voxel_m = bag.require_voxel_m(voxel_m)
    bag.GEO.VOXEL_LEAF_M = voxel_m
    golden_paths = bag.list_golden_paths(args.golden)
    jobs = bag.load_jobs(golden_paths, detection_id=args.detection_id, label=args.label)
    stamps = tuple(target_ns for _path, _frame, target_ns, _dets in jobs)
    if need_color is None:
        need_color = args.out is not None
    frames = bag.read_aligned_frames(args.bag, stamps, need_color=need_color)
    geo = bag.GEO
    records: list[dict[str, Any]] = []
    for path, _frame, target_ns, detections in jobs:
        depth, intrinsics, color_rgb = frames[target_ns]
        fx = float(intrinsics["fx"])
        fy = float(intrinsics["fy"])
        cx = float(intrinsics["cx"])
        cy = float(intrinsics["cy"])
        image_width = int(intrinsics["width"])
        image_height = int(intrinsics["height"])
        frame_planes = None
        table_remove = not args.no_table_remove
        if table_remove:
            frame_planes = bag.sequential_support_planes(
                depth,
                depth_scale=scale,
                fx=fx,
                fy=fy,
                cx=cx,
                cy=cy,
                voxel_m=voxel_m,
            )
        for detection in detections:
            label = str(detection.get("label", ""))
            det_id = str(detection.get("detection_id", ""))
            work_depth = depth
            removal = None
            if table_remove:
                removal = bag.apply_table_removal(
                    depth,
                    detection,
                    depth_scale=scale,
                    fx=fx,
                    fy=fy,
                    cx=cx,
                    cy=cy,
                    image_width=image_width,
                    image_height=image_height,
                    planes=frame_planes,
                    voxel_m=voxel_m,
                )
            if removal is not None and removal.support is None:
                sampled, segments = [], []
            else:
                if removal is not None:
                    work_depth = removal.depth
                region = bag.region_from_detection(
                    detection, depth=work_depth, intrinsics=intrinsics, depth_scale=scale
                )
                sampled, segments, _pieces = bag.grasp_stage_layers(region)
            occupied, faces = SKEL.topdown_occupancy(
                geo, sampled, segments, occupancy_fill=args.occupancy_fill
            )
            skel = SKEL.skeletonize(occupied)
            records.append(
                {
                    "path": path,
                    "target_ns": target_ns,
                    "label": label,
                    "det_id": det_id,
                    "occupied": occupied,
                    "skel": skel,
                    "sampled": sampled,
                    "faces": faces,
                    "removal": removal,
                    "work_depth": work_depth,
                    "color_rgb": color_rgb,
                    "intrinsics": intrinsics,
                    "detection": detection,
                }
            )
    return bag, voxel_m, scale, records


def grasp_one(
    rec: dict[str, Any],
    *,
    voxel_m: float,
    max_aperture_m: float,
    dt_jump_m: float,
    handle_inset_m: float,
    grip_floor_m: float,
    com_weight: float = DEFAULT_COM_WEIGHT,
    sym_score_min: float = DEFAULT_SYM_SCORE_MIN,
    com_off_scale: float = DEFAULT_COM_OFF_SCALE,
    dt_range_scale: float = DEFAULT_DT_RANGE_SCALE,
    contact: str = CONTACT_ANTIPODAL,
    rdp_m: float = DEFAULT_RDP_M,
) -> tuple[AsymPolicy, list[Any]]:
    skel = rec["skel"]
    return search_asymmetric(
        rec["occupied"],
        voxel_m=voxel_m,
        max_aperture_m=max_aperture_m,
        dt_jump_m=dt_jump_m,
        handle_inset_m=handle_inset_m,
        grip_floor_m=grip_floor_m,
        fat_handle=rec["label"] in FAT_HANDLE_LABELS,
        skeleton=skel.skeleton,
        endpoints=skel.endpoints,
        junctions=skel.junctions,
        distance=skel.distance,
        com_weight=com_weight,
        sym_score_min=sym_score_min,
        com_off_scale=com_off_scale,
        dt_range_scale=dt_range_scale,
        contact=contact,
        rdp_m=rdp_m,
    )


def write_record_pngs(
    bag: Any,
    rec: dict[str, Any],
    *,
    voxel_m: float,
    policy: AsymPolicy,
    grasps: Sequence[Any],
    out_root: Path,
    loop: Sequence[tuple[float, float]] | None = None,
) -> None:
    color_rgb = rec["color_rgb"]
    if color_rgb is None:
        raise SystemExit("--out 인데 color 프레임이 없습니다")
    out_dir = out_root / rec["path"].stem
    stem = bag.file_stem(rec["label"], rec["det_id"])
    occupied = rec["occupied"]
    skel = rec["skel"]
    w, h, top_rgb = SKEL.render_topdown(skel, show_dt=False)
    overlay_policy(top_rgb, width=w, height=h, occupied=occupied, policy=policy, voxel_m=voxel_m)
    if loop:
        overlay_loop(top_rgb, width=w, height=h, occupied=occupied, loop=loop, voxel_m=voxel_m)
    ANTI.overlay_circles(
        top_rgb, width=w, height=h, occupied=occupied, grasps=grasps, voxel_m=voxel_m
    )
    top_path = out_dir / f"{stem}-asymm.png"
    bag.write_png(top_path, w, h, top_rgb)
    dw, dh, dt_rgb = SKEL.render_topdown(skel, show_dt=True)
    overlay_policy(dt_rgb, width=dw, height=dh, occupied=occupied, policy=policy, voxel_m=voxel_m)
    if loop:
        overlay_loop(dt_rgb, width=dw, height=dh, occupied=occupied, loop=loop, voxel_m=voxel_m)
    ANTI.overlay_circles(
        dt_rgb, width=dw, height=dh, occupied=occupied, grasps=grasps, voxel_m=voxel_m
    )
    dt_path = out_dir / f"{stem}-asymm-dt.png"
    bag.write_png(dt_path, dw, dh, dt_rgb)
    geo = bag.GEO
    z_of = SKEL.cell_median_z(geo, rec["sampled"], occupied)
    zs = list(z_of.values())
    fallback_z = sorted(zs)[len(zs) // 2] if zs else 0.4
    hyps = [
        ANTI.as_hypothesis(item, z_of.get(item.cell, fallback_z), geo) for item in grasps[:MAX_DRAW]
    ]
    bag.render_preview(
        color_rgb=color_rgb,
        depth=rec["work_depth"],
        detection=rec["detection"],
        hypotheses=hyps,
        intrinsics=rec["intrinsics"],
    )
    for png_path in (top_path, dt_path):
        print(f"    wrote {png_path} (not for git)")


def run_jobs(
    args: argparse.Namespace,
    *,
    write_png: bool = True,
) -> list[dict[str, Any]]:
    bag, voxel_m, scale, records = load_occupancy_frames(args)
    geo = bag.GEO
    max_aperture = float(geo.GRIPPER_MAX_APERTURE_M)
    inset = args.handle_inset_m
    if inset is None:
        inset = DEFAULT_HANDLE_INSET_M
    com_weight = float(getattr(args, "com_weight", DEFAULT_COM_WEIGHT))
    sym_score_min = float(getattr(args, "sym_score_min", DEFAULT_SYM_SCORE_MIN))
    com_off_scale = float(getattr(args, "com_off_scale", DEFAULT_COM_OFF_SCALE))
    dt_range_scale = float(getattr(args, "dt_range_scale", DEFAULT_DT_RANGE_SCALE))
    rows: list[dict[str, Any]] = []
    print(f"bag: {args.bag}")
    print(f"golden: {args.golden} ({len({r['path'] for r in records})} frame(s))")
    print(
        f"depth_scale={scale} voxel_m={voxel_m} occupancy_fill={args.occupancy_fill} "
        f"handle_inset_m={inset} grip_floor_m={args.grip_floor_m} "
        f"com_weight={com_weight} sym_score_min={sym_score_min} "
        f"contact={getattr(args, 'contact', CONTACT_ANTIPODAL)} "
        f"rdp_m={getattr(args, 'rdp_m', DEFAULT_RDP_M)}"
    )
    print("geometry.py unchanged; antipodal diameter reused; asymmetric station is harness-only")
    last_frame = None
    for rec in records:
        path = rec["path"]
        if path != last_frame:
            print(f"frame {path.name} stamp={bag.format_stamp_ns(rec['target_ns'])}")
            last_frame = path
        policy, grasps = grasp_one(
            rec,
            voxel_m=voxel_m,
            max_aperture_m=max_aperture,
            dt_jump_m=args.dt_jump_m,
            handle_inset_m=inset,
            grip_floor_m=args.grip_floor_m,
            com_weight=com_weight,
            sym_score_min=sym_score_min,
            com_off_scale=com_off_scale,
            dt_range_scale=dt_range_scale,
            contact=getattr(args, "contact", CONTACT_ANTIPODAL),
            rdp_m=float(getattr(args, "rdp_m", DEFAULT_RDP_M)),
        )
        print(
            f"  detection {rec['label']} {rec['det_id']} points={len(rec['sampled'])} "
            f"faces={rec['faces']} antipodal={len(grasps)}"
        )
        if rec["removal"] is not None:
            for line in bag.format_table_report(rec["removal"]):
                print(line)
        print(SKEL.format_skeleton_line(rec["skel"], voxel_m=voxel_m, faces=rec["faces"]))
        print(format_policy_line(policy, voxel_m))
        for index, grasp in enumerate(grasps[:MAX_DRAW], start=1):
            print(ANTI.format_grasp_line(index, grasp))
        if not grasps:
            print("    (empty list — no fabricated pose)")
        top = grasps[0] if grasps else None
        rows.append(
            {
                "frame": path.stem,
                "label": rec["label"],
                "kind": policy.kind,
                "width_m": None if top is None else top.width_m,
                "center": None if top is None else top.center,
                "station": policy.station,
                "quality": None if top is None else top.quality,
                "n": len(grasps),
            }
        )
        if not write_png or args.out is None:
            continue
        out_root = args.out.expanduser()
        if out_root.suffix.lower() == ".png":
            out_root = out_root.with_suffix("")
        loop = None
        if getattr(args, "contact", CONTACT_ANTIPODAL) == CONTACT_SEGMENT:
            loop = simplified_boundary_m(
                rec["occupied"],
                voxel_m=voxel_m,
                rdp_m=float(getattr(args, "rdp_m", DEFAULT_RDP_M)),
            )
        write_record_pngs(
            bag,
            rec,
            voxel_m=voxel_m,
            policy=policy,
            grasps=grasps,
            out_root=out_root,
            loop=loop,
        )
    return rows


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    run_jobs(args, write_png=args.out is not None)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
