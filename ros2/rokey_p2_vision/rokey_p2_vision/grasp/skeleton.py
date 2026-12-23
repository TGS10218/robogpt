"""Top-down occupancy skeleton (Zhang-Suen). ROS- and detector-SDK free.

Used by ``propose_grasps``. Bag PNG helpers stay in
``scripts/grasp_skeleton_from_bag.py``.
"""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

SPUR_CELLS_DEFAULT = 3
N8 = (
    (-1, -1),
    (-1, 0),
    (-1, 1),
    (0, -1),
    (0, 1),
    (1, -1),
    (1, 0),
    (1, 1),
)
N4 = ((0, -1), (1, 0), (0, 1), (-1, 0))
_INF = 10**9
# 세선화 고리는 occupancy 구멍 메움 이후에는 전부 아티팩트다.
# (이 하네스의 bag 경로는 geometry._segment_occupancy 가 먼저 메운다.)
PARALLEL_SEP = 2.75
OPPOSITE_DOT = -0.35
ACUTE_FORK_DOT = 0.85

# 3-4 chamfer: orthogonal step 3, diagonal 4. mm ≈ units/3 * voxel_m * 1000.
CHAMFER_ORTHO = 3
CHAMFER_DIAG = 4


@dataclass(frozen=True)
class SkeletonResult:
    occupied: frozenset[tuple[int, int]]
    skeleton: frozenset[tuple[int, int]]
    junctions: frozenset[tuple[int, int]]
    endpoints: frozenset[tuple[int, int]]
    distance: Mapping[tuple[int, int], int]


def crossing_number(
    cells: set[tuple[int, int]] | frozenset[tuple[int, int]], cell: tuple[int, int]
) -> int:
    """Rutovitz A: 8-ring 0→1 transitions. 1=끝, 2=줄기, ≥3=분기. 대각 이웃은 차수를 부풀린다."""

    x, y = cell
    ring = (
        (x, y - 1) in cells,
        (x + 1, y - 1) in cells,
        (x + 1, y) in cells,
        (x + 1, y + 1) in cells,
        (x, y + 1) in cells,
        (x - 1, y + 1) in cells,
        (x - 1, y) in cells,
        (x - 1, y - 1) in cells,
    )
    return sum(1 for i in range(8) if (not ring[i]) and ring[(i + 1) % 8])


def _next_along(
    work: set[tuple[int, int]], current: tuple[int, int], previous: tuple[int, int] | None
) -> tuple[int, int] | None:
    """한 칸 전진. 4-이웃을 우선해 대각선이 줄기를 분기로 착각하지 않게 한다."""

    x, y = current
    ortho = [
        (x + dx, y + dy)
        for dx, dy in N4
        if (x + dx, y + dy) in work and (x + dx, y + dy) != previous
    ]
    if len(ortho) == 1:
        return ortho[0]
    if len(ortho) > 1:
        return None
    diag = [
        (x + dx, y + dy)
        for dx, dy in N8
        if (x + dx, y + dy) in work and (x + dx, y + dy) != previous
    ]
    if len(diag) == 1:
        return diag[0]
    return None


def components(cells: set[tuple[int, int]] | frozenset[tuple[int, int]]) -> int:
    pending = set(cells)
    count = 0
    while pending:
        start = pending.pop()
        count += 1
        stack = [start]
        while stack:
            x, y = stack.pop()
            for dx, dy in N8:
                nbr = (x + dx, y + dy)
                if nbr in pending:
                    pending.discard(nbr)
                    stack.append(nbr)
    return count


def chamfer_dt(occupied: set[tuple[int, int]]) -> dict[tuple[int, int], int]:
    """Distance from the unoccupied side. Empty occupancy → empty map."""

    if not occupied:
        return {}
    xs = [c[0] for c in occupied]
    ys = [c[1] for c in occupied]
    x0, x1 = min(xs) - 1, max(xs) + 1
    y0, y1 = min(ys) - 1, max(ys) + 1
    width = x1 - x0 + 1
    height = y1 - y0 + 1
    grid = [[0] * width for _ in range(height)]
    for y in range(height):
        for x in range(width):
            if (x + x0, y + y0) in occupied:
                grid[y][x] = _INF
    for y in range(height):
        for x in range(width):
            value = grid[y][x]
            if y > 0:
                value = min(value, grid[y - 1][x] + CHAMFER_ORTHO)
                if x > 0:
                    value = min(value, grid[y - 1][x - 1] + CHAMFER_DIAG)
                if x + 1 < width:
                    value = min(value, grid[y - 1][x + 1] + CHAMFER_DIAG)
            if x > 0:
                value = min(value, grid[y][x - 1] + CHAMFER_ORTHO)
            grid[y][x] = value
    for y in range(height - 1, -1, -1):
        for x in range(width - 1, -1, -1):
            value = grid[y][x]
            if y + 1 < height:
                value = min(value, grid[y + 1][x] + CHAMFER_ORTHO)
                if x > 0:
                    value = min(value, grid[y + 1][x - 1] + CHAMFER_DIAG)
                if x + 1 < width:
                    value = min(value, grid[y + 1][x + 1] + CHAMFER_DIAG)
            if x + 1 < width:
                value = min(value, grid[y][x + 1] + CHAMFER_ORTHO)
            grid[y][x] = value
    return {
        (x + x0, y + y0): grid[y][x]
        for y in range(height)
        for x in range(width)
        if (x + x0, y + y0) in occupied
    }


def chamfer_feature_transform(
    occupied: set[tuple[int, int]],
) -> tuple[dict[tuple[int, int], int], dict[tuple[int, int], tuple[int, int]]]:
    """3-4 chamfer DT plus nearest background cell (feature transform).

    Distance values match ``chamfer_dt``. Each occupied cell maps to one
    nearest unoccupied cell. On a ridge the opposite background is recovered
    by walking the reverse of that vector, not by storing a second feature.
    """

    if not occupied:
        return {}, {}
    xs = [c[0] for c in occupied]
    ys = [c[1] for c in occupied]
    x0, x1 = min(xs) - 1, max(xs) + 1
    y0, y1 = min(ys) - 1, max(ys) + 1
    width = x1 - x0 + 1
    height = y1 - y0 + 1
    grid = [[0] * width for _ in range(height)]
    feat: list[list[tuple[int, int] | None]] = [[None] * width for _ in range(height)]
    for y in range(height):
        for x in range(width):
            cell = (x + x0, y + y0)
            if cell in occupied:
                grid[y][x] = _INF
            else:
                feat[y][x] = cell
    for y in range(height):
        for x in range(width):
            value = grid[y][x]
            site = feat[y][x]
            if y > 0:
                cand = grid[y - 1][x] + CHAMFER_ORTHO
                if cand < value:
                    value, site = cand, feat[y - 1][x]
                if x > 0:
                    cand = grid[y - 1][x - 1] + CHAMFER_DIAG
                    if cand < value:
                        value, site = cand, feat[y - 1][x - 1]
                if x + 1 < width:
                    cand = grid[y - 1][x + 1] + CHAMFER_DIAG
                    if cand < value:
                        value, site = cand, feat[y - 1][x + 1]
            if x > 0:
                cand = grid[y][x - 1] + CHAMFER_ORTHO
                if cand < value:
                    value, site = cand, feat[y][x - 1]
            grid[y][x] = value
            feat[y][x] = site
    for y in range(height - 1, -1, -1):
        for x in range(width - 1, -1, -1):
            value = grid[y][x]
            site = feat[y][x]
            if y + 1 < height:
                cand = grid[y + 1][x] + CHAMFER_ORTHO
                if cand < value:
                    value, site = cand, feat[y + 1][x]
                if x > 0:
                    cand = grid[y + 1][x - 1] + CHAMFER_DIAG
                    if cand < value:
                        value, site = cand, feat[y + 1][x - 1]
                if x + 1 < width:
                    cand = grid[y + 1][x + 1] + CHAMFER_DIAG
                    if cand < value:
                        value, site = cand, feat[y + 1][x + 1]
            if x + 1 < width:
                cand = grid[y][x + 1] + CHAMFER_ORTHO
                if cand < value:
                    value, site = cand, feat[y][x + 1]
            grid[y][x] = value
            feat[y][x] = site
    distance: dict[tuple[int, int], int] = {}
    feature: dict[tuple[int, int], tuple[int, int]] = {}
    for y in range(height):
        for x in range(width):
            cell = (x + x0, y + y0)
            if cell not in occupied:
                continue
            distance[cell] = grid[y][x]
            site = feat[y][x]
            if site is not None:
                feature[cell] = site
    return distance, feature


def _to_grid(
    cells: set[tuple[int, int]], *, pad: int = 1
) -> tuple[list[list[bool]], int, int, int, int]:
    xs = [c[0] for c in cells]
    ys = [c[1] for c in cells]
    x0, x1 = min(xs) - pad, max(xs) + pad
    y0, y1 = min(ys) - pad, max(ys) + pad
    width = x1 - x0 + 1
    height = y1 - y0 + 1
    grid = [[False] * width for _ in range(height)]
    for x, y in cells:
        grid[y - y0][x - x0] = True
    return grid, x0, y0, width, height


def _from_grid(grid: list[list[bool]], x0: int, y0: int) -> set[tuple[int, int]]:
    out: set[tuple[int, int]] = set()
    for iy, row in enumerate(grid):
        for ix, filled in enumerate(row):
            if filled:
                out.add((ix + x0, iy + y0))
    return out


def zhang_suen_thin(occupied: set[tuple[int, int]]) -> set[tuple[int, int]]:
    """8-connected topology-preserving thinning. Empty → empty."""

    if not occupied:
        return set()
    grid, x0, y0, width, height = _to_grid(occupied)
    changed = True
    guard = 0
    while changed and guard < 4096:
        guard += 1
        changed = False
        for step in (0, 1):
            doomed: list[tuple[int, int]] = []
            for iy in range(1, height - 1):
                row = grid[iy]
                for ix in range(1, width - 1):
                    if not row[ix]:
                        continue
                    p2 = grid[iy - 1][ix]
                    p3 = grid[iy - 1][ix + 1]
                    p4 = grid[iy][ix + 1]
                    p5 = grid[iy + 1][ix + 1]
                    p6 = grid[iy + 1][ix]
                    p7 = grid[iy + 1][ix - 1]
                    p8 = grid[iy][ix - 1]
                    p9 = grid[iy - 1][ix - 1]
                    ring = (p2, p3, p4, p5, p6, p7, p8, p9)
                    black = sum(ring)
                    if black < 2 or black > 6:
                        continue
                    transitions = 0
                    for index in range(8):
                        if (not ring[index]) and ring[(index + 1) % 8]:
                            transitions += 1
                    if transitions != 1:
                        continue
                    if step == 0:
                        if p2 and p4 and p6:
                            continue
                        if p4 and p6 and p8:
                            continue
                    else:
                        if p2 and p4 and p8:
                            continue
                        if p2 and p6 and p8:
                            continue
                    doomed.append((iy, ix))
            for iy, ix in doomed:
                grid[iy][ix] = False
                changed = True
    return _from_grid(grid, x0, y0)


def prune_spurs(skeleton: set[tuple[int, int]], *, max_len: int) -> set[tuple[int, int]]:
    """Delete walks from an endpoint that hit a junction within ``max_len`` cells."""

    if max_len <= 0 or not skeleton:
        return set(skeleton)
    work = set(skeleton)
    changed = True
    guard = 0
    while changed and guard < 4096:
        guard += 1
        changed = False
        endpoints = [cell for cell in work if crossing_number(work, cell) == 1]
        for start in endpoints:
            if start not in work or crossing_number(work, start) != 1:
                continue
            path = [start]
            previous: tuple[int, int] | None = None
            current = start
            while True:
                nxt = _next_along(work, current, previous)
                if nxt is None:
                    break
                previous = current
                current = nxt
                path.append(current)
                if len(path) > max_len:
                    break
            if len(path) <= max_len and crossing_number(work, path[-1]) >= 3:
                for cell in path[:-1]:
                    work.discard(cell)
                changed = True
    return work


def classify(
    skeleton: set[tuple[int, int]],
) -> tuple[set[tuple[int, int]], set[tuple[int, int]]]:
    endpoints = {cell for cell in skeleton if crossing_number(skeleton, cell) == 1}
    junctions = {cell for cell in skeleton if crossing_number(skeleton, cell) >= 3}
    return endpoints, junctions


def _neighbors(skel: set[tuple[int, int]], cell: tuple[int, int]) -> list[tuple[int, int]]:
    x, y = cell
    return [(x + dx, y + dy) for dx, dy in N8 if (x + dx, y + dy) in skel]


def _unit(dx: float, dy: float) -> tuple[float, float]:
    norm = math.hypot(dx, dy)
    if norm <= 1e-12:
        return (0.0, 0.0)
    return (dx / norm, dy / norm)


def _clusters(cells: set[tuple[int, int]]) -> list[set[tuple[int, int]]]:
    pending = set(cells)
    groups: list[set[tuple[int, int]]] = []
    while pending:
        start = pending.pop()
        group = {start}
        stack = [start]
        while stack:
            x, y = stack.pop()
            for dx, dy in N8:
                nbr = (x + dx, y + dy)
                if nbr in pending:
                    pending.discard(nbr)
                    group.add(nbr)
                    stack.append(nbr)
        groups.append(group)
    return groups


def _enclosed_empty(occupied: set[tuple[int, int]]) -> list[set[tuple[int, int]]]:
    if not occupied:
        return []
    xs = [c[0] for c in occupied]
    ys = [c[1] for c in occupied]
    x0, x1 = min(xs) - 1, max(xs) + 1
    y0, y1 = min(ys) - 1, max(ys) + 1
    outside: set[tuple[int, int]] = set()
    queue: deque[tuple[int, int]] = deque()

    def try_add(cell: tuple[int, int]) -> None:
        cx, cy = cell
        if cx < x0 or cx > x1 or cy < y0 or cy > y1:
            return
        if cell in occupied or cell in outside:
            return
        outside.add(cell)
        queue.append(cell)

    for x in range(x0, x1 + 1):
        try_add((x, y0))
        try_add((x, y1))
    for y in range(y0, y1 + 1):
        try_add((x0, y))
        try_add((x1, y))
    while queue:
        x, y = queue.popleft()
        for dx, dy in N4:
            try_add((x + dx, y + dy))
    seen = set(outside)
    seen.update(occupied)
    holes: list[set[tuple[int, int]]] = []
    for x in range(x0, x1 + 1):
        for y in range(y0, y1 + 1):
            cell = (x, y)
            if cell in seen:
                continue
            blob: set[tuple[int, int]] = set()
            queue.append(cell)
            seen.add(cell)
            while queue:
                px, py = queue.popleft()
                blob.add((px, py))
                for dx, dy in N4:
                    nxt = (px + dx, py + dy)
                    if nxt in seen or nxt[0] < x0 or nxt[0] > x1 or nxt[1] < y0 or nxt[1] > y1:
                        continue
                    if nxt in occupied:
                        continue
                    seen.add(nxt)
                    queue.append(nxt)
            holes.append(blob)
    return holes


def morph_close_1(occupied: set[tuple[int, int]]) -> set[tuple[int, int]]:
    """Voxel 1칸 닫힘: N4 팽창 뒤 N4 침식. 폭 1 틈·닫힌 1칸만 메운다."""

    if not occupied:
        return set()
    dilated = set(occupied)
    for x, y in occupied:
        for dx, dy in N4:
            dilated.add((x + dx, y + dy))
    return {(x, y) for x, y in dilated if all((x + dx, y + dy) in dilated for dx, dy in N4)}


def fill_thin_holes(skeleton: set[tuple[int, int]]) -> set[tuple[int, int]]:
    """세선화가 만든 고리 내부를 메운다. 이후 다시 얇힌다."""

    work = set(skeleton)
    for hole in _enclosed_empty(work):
        work.update(hole)
    return work


def _mean_dt(path: Sequence[tuple[int, int]], distance: Mapping[tuple[int, int], int]) -> float:
    if not path:
        return 0.0
    return sum(distance.get(cell, 0) for cell in path) / float(len(path))


def _mean_sep(path_a: Sequence[tuple[int, int]], path_b: Sequence[tuple[int, int]]) -> float:
    inner_a = list(path_a[1:-1]) or list(path_a)
    inner_b = list(path_b[1:-1]) or list(path_b)

    def nearest(point: tuple[int, int], other: Sequence[tuple[int, int]]) -> float:
        return min(math.hypot(point[0] - q[0], point[1] - q[1]) for q in other)

    dists = [nearest(p, inner_b) for p in inner_a]
    dists.extend(nearest(p, inner_a) for p in inner_b)
    return sum(dists) / float(len(dists))


def _nodes(skel: set[tuple[int, int]]) -> set[tuple[int, int]]:
    return {cell for cell in skel if crossing_number(skel, cell) != 2}


def _chains(skel: set[tuple[int, int]]) -> list[list[tuple[int, int]]]:
    nodes = _nodes(skel)
    chains: list[list[tuple[int, int]]] = []
    used: set[tuple[tuple[int, int], tuple[int, int]]] = set()
    for node in nodes:
        for nbr in _neighbors(skel, node):
            edge = (node, nbr)
            rev = (nbr, node)
            if edge in used or rev in used:
                continue
            used.add(edge)
            path = [node, nbr]
            prev, cur = node, nbr
            while cur not in nodes:
                nxt = _next_along(skel, cur, prev)
                if nxt is None:
                    break
                used.add((cur, nxt))
                path.append(nxt)
                prev, cur = cur, nxt
                if len(path) > 10000:
                    break
            chains.append(path)
    return chains


def collapse_parallel_corridors(
    skeleton: set[tuple[int, int]], distance: Mapping[tuple[int, int], int]
) -> set[tuple[int, int]]:
    """같은 두 노드를 잇는 평행 이중 능선 중 거리변환이 낮은 쪽을 지운다."""

    work = set(skeleton)
    grouped: dict[frozenset[tuple[int, int]], list[list[tuple[int, int]]]] = {}
    for path in _chains(work):
        if len(path) < 3:
            continue
        key = frozenset({path[0], path[-1]})
        grouped.setdefault(key, []).append(path)
    for paths in grouped.values():
        if len(paths) < 2:
            continue
        best_i, best_j, best_sep = 0, 1, 10**9
        for i, left in enumerate(paths):
            for j, right in enumerate(paths):
                if j <= i:
                    continue
                sep = _mean_sep(left, right)
                if sep < best_sep:
                    best_i, best_j, best_sep = i, j, sep
        if best_sep > PARALLEL_SEP:
            continue
        left, right = paths[best_i], paths[best_j]
        drop = left if _mean_dt(left, distance) < _mean_dt(right, distance) else right
        for cell in drop[1:-1]:
            work.discard(cell)
    return work


def _arm_dir(cluster: set[tuple[int, int]], path: Sequence[tuple[int, int]]) -> tuple[float, float]:
    cx = sum(cell[0] for cell in cluster) / float(len(cluster))
    cy = sum(cell[1] for cell in cluster) / float(len(cluster))
    ex, ey = path[-1]
    return _unit(ex - cx, ey - cy)


def _cluster_arms(
    skel: set[tuple[int, int]], cluster: set[tuple[int, int]]
) -> list[list[tuple[int, int]]]:
    nodes = _nodes(skel)
    claimed = set(cluster)
    arms: list[list[tuple[int, int]]] = []
    for cell in cluster:
        for nbr in _neighbors(skel, cell):
            if nbr in claimed:
                continue
            path = [nbr]
            claimed.add(nbr)
            prev, cur = cell, nbr
            while True:
                if cur in nodes and cur != nbr:
                    break
                nxt = _next_along(skel, cur, prev)
                if nxt is None or nxt in cluster:
                    break
                if nxt in claimed:
                    break
                prev, cur = cur, nxt
                path.append(cur)
                claimed.add(cur)
                if cur in nodes:
                    break
                if len(path) > 10000:
                    break
            arms.append(path)
    return arms


def prune_opposite_of_longest(skeleton: set[tuple[int, int]]) -> set[tuple[int, int]]:
    """굵은 T 머리가 + 가 될 때, 가장 긴 팔(손잡이)의 반대쪽 짧은 연장을 자른다."""

    work = set(skeleton)
    _ends, junctions = classify(work)
    for cluster in _clusters(junctions):
        arms = _cluster_arms(work, cluster)
        if len(arms) < 4:
            continue
        lengths = [len(arm) for arm in arms]
        long_i = max(range(len(arms)), key=lambda i: lengths[i])
        dirs = [_arm_dir(cluster, arm) for arm in arms]
        lx, ly = dirs[long_i]
        opp_i = None
        opp_dot = 1.0
        for i, (dx, dy) in enumerate(dirs):
            if i == long_i:
                continue
            dot = lx * dx + ly * dy
            if dot < opp_dot:
                opp_dot = dot
                opp_i = i
        if opp_i is None or opp_dot > OPPOSITE_DOT:
            continue
        for cell in arms[opp_i]:
            if cell not in cluster:
                work.discard(cell)
    return work


def prune_acute_forks(skeleton: set[tuple[int, int]]) -> set[tuple[int, int]]:
    """한 분기에서 거의 같은 방향으로 두 팔이 나가면 짧은 쪽은 발톱 이중선이다."""

    work = set(skeleton)
    _ends, junctions = classify(work)
    for cluster in _clusters(junctions):
        arms = _cluster_arms(work, cluster)
        if len(arms) < 2:
            continue
        dirs = [_arm_dir(cluster, arm) for arm in arms]
        drop: set[int] = set()
        for i in range(len(arms)):
            for j in range(i + 1, len(arms)):
                if i in drop or j in drop:
                    continue
                dot = dirs[i][0] * dirs[j][0] + dirs[i][1] * dirs[j][1]
                if dot < ACUTE_FORK_DOT:
                    continue
                loser = i if len(arms[i]) <= len(arms[j]) else j
                drop.add(loser)
        for i in drop:
            for cell in arms[i]:
                if cell not in cluster:
                    work.discard(cell)
    return work


def skeletonize(
    occupied: set[tuple[int, int]], *, spur_cells: int = SPUR_CELLS_DEFAULT
) -> SkeletonResult:
    filled = set(occupied)
    distance = chamfer_dt(filled)
    thin = zhang_suen_thin(filled)
    pruned = prune_spurs(thin, max_len=spur_cells)
    closed = fill_thin_holes(pruned)
    if closed != pruned:
        pruned = prune_spurs(zhang_suen_thin(closed), max_len=spur_cells)
    pruned = collapse_parallel_corridors(pruned, distance)
    pruned = prune_opposite_of_longest(pruned)
    pruned = prune_acute_forks(pruned)
    pruned = prune_spurs(pruned, max_len=spur_cells)
    endpoints, junctions = classify(pruned)
    return SkeletonResult(
        occupied=frozenset(filled),
        skeleton=frozenset(pruned),
        junctions=frozenset(junctions),
        endpoints=frozenset(endpoints),
        distance=distance,
    )
