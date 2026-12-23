#!/usr/bin/env python3
"""Draw synthetic grasp hypotheses on a depth image (no ROS, no camera).

This is a Track B debug view, not the runtime ``/rokey/grasp/poses`` topic.
That topic is owned by ``detection_node`` and is not wired yet.

Usage:
    python3 scripts/render_grasp_geometry.py
    python3 scripts/render_grasp_geometry.py --out artifacts/grasp-preview
"""

from __future__ import annotations

import argparse
import importlib.util
import math
import struct
import sys
import zlib
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
GRASP_DIR = ROOT / "ros2" / "rokey_p2_vision" / "rokey_p2_vision" / "grasp"

IMAGE_WIDTH = 120
IMAGE_HEIGHT = 90
FX = 300.0
FY = 300.0
CX = IMAGE_WIDTH / 2.0
CY = IMAGE_HEIGHT / 2.0
DEPTH_SCALE = 0.001
TOP_Z_MM = 400
SCALE = 8
MAX_DRAW = 8


def _load_grasp() -> tuple[object, object]:
    parent_name = "rokey_p2_vision"
    pkg_name = "rokey_p2_vision.grasp"
    parent = sys.modules.get(parent_name)
    if parent is None:
        parent = ModuleType(parent_name)
        parent.__path__ = [str(GRASP_DIR.parent)]
        sys.modules[parent_name] = parent
    pkg = sys.modules.get(pkg_name)
    if pkg is None:
        pkg = ModuleType(pkg_name)
        pkg.__path__ = [str(GRASP_DIR)]
        pkg.__file__ = str(GRASP_DIR / "__init__.py")
        sys.modules[pkg_name] = pkg
    types_name = f"{pkg_name}.types"
    if types_name not in sys.modules:
        spec = importlib.util.spec_from_file_location(types_name, GRASP_DIR / "types.py")
        if spec is None or spec.loader is None:
            raise RuntimeError("cannot load grasp types")
        module = importlib.util.module_from_spec(spec)
        sys.modules[types_name] = module
        spec.loader.exec_module(module)
    geo_name = f"{pkg_name}.geometry"
    if geo_name not in sys.modules:
        spec = importlib.util.spec_from_file_location(geo_name, GRASP_DIR / "geometry.py")
        if spec is None or spec.loader is None:
            raise RuntimeError("cannot load grasp geometry")
        module = importlib.util.module_from_spec(spec)
        sys.modules[geo_name] = module
        spec.loader.exec_module(module)
    types_mod = sys.modules[types_name]
    return sys.modules[geo_name].propose_grasps, types_mod.GraspRegion


propose_grasps, GraspRegion = _load_grasp()
GEO = sys.modules["rokey_p2_vision.grasp.geometry"]

PIECE_COLORS = (
    (56, 196, 92),
    (232, 148, 36),
    (72, 124, 228),
    (214, 84, 168),
    (32, 186, 186),
    (196, 208, 48),
    (228, 88, 64),
    (148, 96, 224),
)
HOLE_COLOR = (176, 48, 64)
ENCLOSED_COLOR = (56, 96, 210)
UNASSIGNED_COLOR = (110, 110, 110)


def _blank() -> list[list[int]]:
    return [[0] * IMAGE_WIDTH for _ in range(IMAGE_HEIGHT)]


def _region(depth: list[list[int]]) -> object:
    return GraspRegion(
        label="preview",
        x=0.0,
        y=0.0,
        width=1.0,
        height=1.0,
        depth=depth,
        depth_scale=DEPTH_SCALE,
        fx=FX,
        fy=FY,
        cx=CX,
        cy=CY,
        image_width=IMAGE_WIDTH,
        image_height=IMAGE_HEIGHT,
    )


def _fill_box(
    depth: list[list[int]], left: int, top: int, right: int, bottom: int, raw: int
) -> None:
    for row in range(top, bottom):
        for col in range(left, right):
            depth[row][col] = raw


def _fill_disk(depth: list[list[int]], cu: float, cv: float, radius_px: float, raw: int) -> None:
    r2 = radius_px * radius_px
    for row in range(IMAGE_HEIGHT):
        for col in range(IMAGE_WIDTH):
            du = (col + 0.5) - cu
            dv = (row + 0.5) - cv
            if du * du + dv * dv <= r2:
                depth[row][col] = raw


def _fill_rotated_box(
    depth: list[list[int]],
    cx: float,
    cy: float,
    half_w: float,
    half_h: float,
    angle_rad: float,
    raw: int,
) -> None:
    c = math.cos(angle_rad)
    s = math.sin(angle_rad)
    for row in range(IMAGE_HEIGHT):
        for col in range(IMAGE_WIDTH):
            dx = (col + 0.5) - cx
            dy = (row + 0.5) - cy
            local_x = c * dx + s * dy
            local_y = -s * dx + c * dy
            if abs(local_x) <= half_w and abs(local_y) <= half_h:
                depth[row][col] = raw


def _regular_polygon(
    cx: float, cy: float, radius: float, sides: int, rotation: float = 0.0
) -> list[tuple[float, float]]:
    return [
        (
            cx + radius * math.cos(rotation + 2.0 * math.pi * i / sides),
            cy + radius * math.sin(rotation + 2.0 * math.pi * i / sides),
        )
        for i in range(sides)
    ]


def _fill_ellipse(
    depth: list[list[int]], cu: float, cv: float, rx: float, ry: float, raw: int
) -> None:
    for row in range(IMAGE_HEIGHT):
        for col in range(IMAGE_WIDTH):
            du = ((col + 0.5) - cu) / rx
            dv = ((row + 0.5) - cv) / ry
            if du * du + dv * dv <= 1.0:
                depth[row][col] = raw


def _fill_polygon(depth: list[list[int]], vertices: list[tuple[float, float]], raw: int) -> None:
    for row in range(IMAGE_HEIGHT):
        for col in range(IMAGE_WIDTH):
            x = col + 0.5
            y = row + 0.5
            inside = False
            count = len(vertices)
            for index in range(count):
                x1, y1 = vertices[index]
                x2, y2 = vertices[(index + 1) % count]
                if (y1 > y) != (y2 > y):
                    at_x = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
                    if x < at_x:
                        inside = not inside
            if inside:
                depth[row][col] = raw


def _quat_rotate(
    xyzw: tuple[float, float, float, float], vec: tuple[float, float, float]
) -> tuple[float, float, float]:
    x, y, z, w = xyzw
    vx, vy, vz = vec
    tx = 2.0 * (y * vz - z * vy)
    ty = 2.0 * (z * vx - x * vz)
    tz = 2.0 * (x * vy - y * vx)
    return (
        vx + w * tx + (y * tz - z * ty),
        vy + w * ty + (z * tx - x * tz),
        vz + w * tz + (x * ty - y * tx),
    )


def _project(xyz: tuple[float, float, float]) -> tuple[float, float] | None:
    x, y, z = xyz
    if z <= 0.0:
        return None
    return FX * x / z + CX, FY * y / z + CY


def _offset(
    origin: tuple[float, float, float], axis: tuple[float, float, float], metres: float
) -> tuple[float, float, float]:
    return (
        origin[0] + axis[0] * metres,
        origin[1] + axis[1] * metres,
        origin[2] + axis[2] * metres,
    )


def _write_png(path: Path, width: int, height: int, rgb: bytearray) -> None:
    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    raw = bytearray()
    stride = width * 3
    for row in range(height):
        raw.append(0)
        raw.extend(rgb[row * stride : (row + 1) * stride])
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + chunk(b"IEND", b"")
    )


def _put(
    rgb: bytearray, width: int, height: int, x: int, y: int, color: tuple[int, int, int]
) -> None:
    if not (0 <= x < width and 0 <= y < height):
        return
    i = (y * width + x) * 3
    rgb[i], rgb[i + 1], rgb[i + 2] = color


def _disk(
    rgb: bytearray,
    width: int,
    height: int,
    cx: int,
    cy: int,
    radius: int,
    color: tuple[int, int, int],
) -> None:
    r2 = radius * radius
    for y in range(cy - radius, cy + radius + 1):
        for x in range(cx - radius, cx + radius + 1):
            if (x - cx) * (x - cx) + (y - cy) * (y - cy) <= r2:
                _put(rgb, width, height, x, y, color)


def _line(
    rgb: bytearray,
    width: int,
    height: int,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    color: tuple[int, int, int],
    thickness: int,
) -> None:
    dx = abs(x1 - x0)
    dy = -abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx + dy
    x, y = x0, y0
    while True:
        _disk(rgb, width, height, x, y, thickness, color)
        if x == x1 and y == y1:
            break
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x += sx
        if e2 <= dx:
            err += dx
            y += sy


def _blend(
    rgb: bytearray,
    width: int,
    height: int,
    x: int,
    y: int,
    color: tuple[int, int, int],
    alpha: float,
) -> None:
    if not (0 <= x < width and 0 <= y < height):
        return
    i = (y * width + x) * 3
    keep = 1.0 - alpha
    rgb[i] = int(rgb[i] * keep + color[0] * alpha)
    rgb[i + 1] = int(rgb[i + 1] * keep + color[1] * alpha)
    rgb[i + 2] = int(rgb[i + 2] * keep + color[2] * alpha)


def _fill_cell(
    rgb: bytearray,
    width: int,
    height: int,
    col: int,
    row: int,
    color: tuple[int, int, int],
    alpha: float,
) -> None:
    for dy in range(SCALE):
        for dx in range(SCALE):
            _blend(rgb, width, height, col * SCALE + dx, row * SCALE + dy, color, alpha)


def _point_in_polygon(x: float, y: float, vertices: list[tuple[float, float]]) -> bool:
    inside = False
    count = len(vertices)
    for index in range(count):
        x1, y1 = vertices[index]
        x2, y2 = vertices[(index + 1) % count]
        if (y1 > y) != (y2 > y):
            at_x = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < at_x:
                inside = not inside
    return inside


def _pixel_xyz(col: int, row: int, z: float) -> tuple[float, float, float]:
    return (((col + 0.5) - CX) * z / FX, ((row + 0.5) - CY) * z / FY, z)


def _unfilled_occupancy(depth: list[list[int]]) -> set[tuple[int, int]]:
    cells: set[tuple[int, int]] = set()
    for row in range(IMAGE_HEIGHT):
        for col in range(IMAGE_WIDTH):
            raw = depth[row][col]
            if raw <= 0:
                continue
            z = raw * DEPTH_SCALE
            if z <= 0.0:
                continue
            cells.add(GEO._xy_cell(_pixel_xyz(col, row, z)))
    return cells


def _hull_holes(depth: list[list[int]]) -> set[tuple[int, int]]:
    occupied = [
        (float(col) + 0.5, float(row) + 0.5)
        for row in range(IMAGE_HEIGHT)
        for col in range(IMAGE_WIDTH)
        if depth[row][col] > 0
    ]
    if len(occupied) < 3:
        return set()
    hull = GEO._convex_hull_2d(occupied)
    if len(hull) < 3:
        return set()
    holes: set[tuple[int, int]] = set()
    for row in range(IMAGE_HEIGHT):
        for col in range(IMAGE_WIDTH):
            if depth[row][col] > 0:
                continue
            if _point_in_polygon(col + 0.5, row + 0.5, hull):
                holes.add((col, row))
    return holes


def _gap_masks(depth: list[list[int]]) -> tuple[set[tuple[int, int]], set[tuple[int, int]]]:
    """Split hull-empty pixels into side-entry-free vs enclosed C-space.

    Open gaps (U slot) are reachable from the map border. Enclosed gaps
    (doughnut hole) are not; 2D finger centres cannot sit there.
    """

    hull_empty = _hull_holes(depth)
    occupancy = _unfilled_occupancy(depth)
    if not occupancy or not hull_empty:
        return (set(), set())
    reachable = GEO._reachable_free(occupancy)
    z_ref = 0.4
    open_gaps: set[tuple[int, int]] = set()
    enclosed: set[tuple[int, int]] = set()
    for col, row in hull_empty:
        cell = GEO._xy_cell(_pixel_xyz(col, row, z_ref))
        if cell in occupancy:
            continue
        if cell in reachable:
            open_gaps.add((col, row))
        else:
            enclosed.add((col, row))
    return (open_gaps, enclosed)


def _stamp_piece(
    grid: list[list[int]],
    depth: list[list[int]],
    u: float,
    v: float,
    piece_id: int,
) -> None:
    iu, iv = int(round(u)), int(round(v))
    for dy in range(-2, 3):
        for dx in range(-2, 3):
            x, y = iu + dx, iv + dy
            if not (0 <= x < IMAGE_WIDTH and 0 <= y < IMAGE_HEIGHT):
                continue
            if grid[y][x] < 0 and depth[y][x] > 0:
                grid[y][x] = piece_id


def _decompose_preview(
    depth: list[list[int]],
) -> tuple[list[list[int]], list[tuple[tuple[int, int], tuple[int, int]]]]:
    grid = [[-1] * IMAGE_WIDTH for _ in range(IMAGE_HEIGHT)]
    cut_px: list[tuple[tuple[int, int], tuple[int, int]]] = []
    cloud = GEO._roi_cloud(_region(depth))
    if cloud is None:
        return grid, cut_px
    cloud = GEO._voxel_downsample(cloud, GEO.VOXEL_LEAF_M)
    if len(cloud) < GEO.MIN_SEGMENT_POINTS:
        return grid, cut_px
    normals = GEO._estimate_normals(cloud, GEO.NORMAL_K)
    piece_id = 0
    for indices in GEO._region_grow(cloud, normals):
        pieces, cuts = GEO._convex_decompose_xy(cloud, indices)
        z_vals = [cloud[i][2] for i in indices]
        z_ref = sum(z_vals) / float(len(z_vals)) if z_vals else 0.4
        if z_ref > 0.0:
            for a, b in cuts:
                ua = FX * a[0] / z_ref + CX
                va = FY * a[1] / z_ref + CY
                ub = FX * b[0] / z_ref + CX
                vb = FY * b[1] / z_ref + CY
                cut_px.append(
                    (
                        (int(round(ua * SCALE)), int(round(va * SCALE))),
                        (int(round(ub * SCALE)), int(round(vb * SCALE))),
                    )
                )
        for piece in pieces:
            for index in piece:
                uv = _project(cloud[index])
                if uv is None:
                    continue
                _stamp_piece(grid, depth, uv[0], uv[1], piece_id)
            piece_id += 1
    return grid, cut_px


def _render(
    depth: list[list[int]],
    hypotheses: list[object],
    title: str,
    out_dir: Path,
) -> Path:
    width = IMAGE_WIDTH * SCALE
    height = IMAGE_HEIGHT * SCALE
    rgb = bytearray(width * height * 3)
    for row in range(IMAGE_HEIGHT):
        for col in range(IMAGE_WIDTH):
            raw = depth[row][col]
            tone = 40 if raw == 0 else 70 + min(170, raw // 4)
            color = (tone, tone, tone + 8 if raw else tone)
            for dy in range(SCALE):
                for dx in range(SCALE):
                    _put(rgb, width, height, col * SCALE + dx, row * SCALE + dy, color)

    piece_map, cut_px = _decompose_preview(depth)
    open_gaps, enclosed = _gap_masks(depth)
    for row in range(IMAGE_HEIGHT):
        for col in range(IMAGE_WIDTH):
            piece_id = piece_map[row][col]
            if piece_id >= 0:
                _fill_cell(
                    rgb, width, height, col, row, PIECE_COLORS[piece_id % len(PIECE_COLORS)], 0.48
                )
            elif depth[row][col] > 0:
                _fill_cell(rgb, width, height, col, row, UNASSIGNED_COLOR, 0.35)
            elif (col, row) in enclosed:
                _fill_cell(rgb, width, height, col, row, ENCLOSED_COLOR, 0.55)
            elif (col, row) in open_gaps:
                _fill_cell(rgb, width, height, col, row, HOLE_COLOR, 0.42)

    for (x0, y0), (x1, y1) in cut_px:
        _line(rgb, width, height, x0, y0, x1, y1, (255, 140, 40), 2)

    svg: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}">',
        f'<rect width="{width}" height="{height}" fill="#1a1a1a"/>',
        f'<text x="12" y="24" fill="#eee" font-size="18" font-family="sans-serif">{title}</text>',
        '<text x="12" y="44" fill="#9ee08a" font-size="13" font-family="sans-serif">'
        "tint = convex piece, maroon = open gap (side-entry), blue = enclosed (no 2D finger)</text>",
        '<text x="12" y="62" fill="#f5d76e" font-size="13" font-family="sans-serif">'
        "yellow = mu_handle, white = finger centre, cyan = close, magenta = major (a)</text>",
    ]

    for rank, hyp in enumerate(hypotheses[:MAX_DRAW], start=1):
        close = _quat_rotate(hyp.xyzw, (1.0, 0.0, 0.0))
        major = _quat_rotate(hyp.xyzw, (0.0, 1.0, 0.0))
        half = hyp.width_m / 2.0
        left = _project(_offset(hyp.xyz, close, -half))
        right = _project(_offset(hyp.xyz, close, half))
        center = _project(hyp.xyz)
        a0 = _project(_offset(hyp.xyz, major, -0.008))
        a1 = _project(_offset(hyp.xyz, major, 0.008))
        if None in (left, right, center, a0, a1):
            continue

        def px(uv: tuple[float, float]) -> tuple[int, int]:
            return int(round(uv[0] * SCALE)), int(round(uv[1] * SCALE))

        cyan = (80, 220, 255) if rank == 1 else (40, 140, 180)
        magenta = (255, 90, 180) if rank == 1 else (160, 50, 110)
        yellow = (255, 220, 70) if rank == 1 else (200, 140, 40)
        _line(rgb, width, height, *px(left), *px(right), cyan, 2 if rank == 1 else 1)
        _line(rgb, width, height, *px(a0), *px(a1), magenta, 2 if rank == 1 else 1)
        _disk(rgb, width, height, *px(center), 5 if rank == 1 else 3, yellow)
        if rank == 1:
            finger_off = hyp.width_m / 2.0 + GEO.FINGER_THICKNESS_M / 2.0
            tip_l = _project(_offset(hyp.xyz, close, -finger_off))
            tip_r = _project(_offset(hyp.xyz, close, finger_off))
            if None not in (tip_l, tip_r):
                _disk(rgb, width, height, *px(tip_l), 6, (250, 250, 255))
                _disk(rgb, width, height, *px(tip_r), 6, (250, 250, 255))
        lx, ly = px(left)
        rx, ry = px(right)
        cx_, cy_ = px(center)
        ax0, ay0 = px(a0)
        ax1, ay1 = px(a1)
        svg.append(
            f'<line x1="{lx}" y1="{ly}" x2="{rx}" y2="{ry}" stroke="#50dcff" '
            f'stroke-width="{3 if rank == 1 else 1.5}" />'
        )
        svg.append(
            f'<line x1="{ax0}" y1="{ay0}" x2="{ax1}" y2="{ay1}" stroke="#ff5ab4" '
            f'stroke-width="{3 if rank == 1 else 1.5}" />'
        )
        svg.append(f'<circle cx="{cx_}" cy="{cy_}" r="{7 if rank == 1 else 4}" fill="#ffdc46"/>')
        svg.append(
            f'<text x="{cx_ + 10}" y="{cy_ - 8}" fill="#ffdc46" font-size="14" '
            f'font-family="sans-serif">#{rank} w={hyp.width_m * 1000:.0f}mm '
            f"q={hyp.quality:.2f}</text>"
        )

    svg.append("</svg>")
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in title.lower())
    png_path = out_dir / f"{stem}.png"
    svg_path = out_dir / f"{stem}.svg"
    _write_png(png_path, width, height, rgb)
    svg_path.write_text("\n".join(svg), encoding="utf-8")
    return png_path, rgb, width, height


def _print_table(title: str, hypotheses: list[object]) -> None:
    print(f"\n{title}: {len(hypotheses)} hypotheses")
    for i, hyp in enumerate(hypotheses[:MAX_DRAW], start=1):
        x, y, z = hyp.xyz
        print(
            f"  #{i} xyz=({x:.3f}, {y:.3f}, {z:.3f}) m  "
            f"width={hyp.width_m * 1000:.1f} mm  quality={hyp.quality:.3f}"
        )
    if not hypotheses:
        print("  (none — fail-closed empty list)")


def _star_vertices(
    cx: float,
    cy: float,
    outer: float,
    inner: float,
    points: int,
    rotation: float,
) -> list[tuple[float, float]]:
    vertices: list[tuple[float, float]] = []
    step = math.pi / points
    for index in range(points * 2):
        radius = outer if index % 2 == 0 else inner
        angle = rotation + index * step
        vertices.append((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
    return vertices


EMPTY_SCENE_NAMES = frozenset({"too-wide"})
# Star points are opposing tapers; empty is an allowed fail-closed outcome.
MAY_BE_EMPTY_SCENE_NAMES = frozenset({"star-5"})
# Handheld tools: YOLO 7-class set plus everyday handles. Rank-1 should be a
# stem/handle/flange, not the whole silhouette span.
TOOL_SCENE_NAMES = frozenset(
    {
        "hammer-tool",
        "wrench-tool",
        "monkeyspanner-tool",
        "screwdriver-tool",
        "pliers-tool",
        "bolt-tool",
        "nail-tool",
        "mug-handle",
        "scissors-tool",
        "knife-tool",
        "dumbbell",
        "fork-tool",
        "spoon-tool",
        "h-beam",
        "bracket-z",
        "key-tool",
        "bottle",
        "hook-tool",
        "stapler",
        "hex-nut",
    }
)
HANDLE_WIDTH_SCENE_NAMES = frozenset(
    {
        "hammer-tool",
        "wrench-tool",
        "monkeyspanner-tool",
        "screwdriver-tool",
        "pliers-tool",
        "bolt-tool",
        "nail-tool",
        "knife-tool",
        "fork-tool",
        "spoon-tool",
        "h-beam",
        "bracket-z",
        "key-tool",
        "hook-tool",
        "stapler",
    }
)


def build_scenes() -> list[tuple[str, list[list[int]]]]:
    """Synthetic top-down silhouettes used by the preview script and tests."""

    mm = FX / 0.4 / 1000.0
    scenes: list[tuple[str, list[list[int]]]] = []

    box = _blank()
    _fill_box(box, 30, 30, 90, 60, TOP_Z_MM)
    scenes.append(("box-80x40mm", box))

    disk = _blank()
    _fill_disk(disk, CX, CY, 35.0 * mm, TOP_Z_MM)
    scenes.append(("cylinder-70mm", disk))

    square = _blank()
    _fill_box(square, 41, 26, 79, 64, TOP_Z_MM)
    scenes.append(("square-50mm", square))

    bar = _blank()
    _fill_box(bar, 26, 38, 94, 52, TOP_Z_MM)
    scenes.append(("bar-90x19mm", bar))

    ellipse = _blank()
    _fill_ellipse(ellipse, CX, CY, 45.0 * mm, 20.0 * mm, TOP_Z_MM)
    scenes.append(("ellipse-90x40mm", ellipse))

    triangle = _blank()
    _fill_polygon(triangle, [(60.0, 18.0), (92.0, 68.0), (28.0, 68.0)], TOP_Z_MM)
    scenes.append(("triangle", triangle))

    right_triangle = _blank()
    _fill_polygon(right_triangle, [(30.0, 22.0), (90.0, 22.0), (30.0, 70.0)], TOP_Z_MM)
    scenes.append(("right-triangle", right_triangle))

    hexagon = _blank()
    _fill_polygon(hexagon, _regular_polygon(CX, CY, 35.0 * mm, 6, 0.0), TOP_Z_MM)
    scenes.append(("hexagon-70mm", hexagon))

    el = _blank()
    _fill_box(el, 28, 32, 88, 46, TOP_Z_MM)
    _fill_box(el, 28, 32, 42, 68, TOP_Z_MM)
    scenes.append(("l-shape", el))

    diamond = _blank()
    _fill_polygon(diamond, [(60.0, 20.0), (88.0, 45.0), (60.0, 70.0), (32.0, 45.0)], TOP_Z_MM)
    scenes.append(("diamond", diamond))

    rotated = _blank()
    _fill_rotated_box(rotated, CX, CY, 45.0 * mm, 10.0 * mm, math.radians(25.0), TOP_Z_MM)
    scenes.append(("rotated-bar-25deg", rotated))

    stadium = _blank()
    _fill_rotated_box(stadium, CX, CY, 28.0 * mm, 12.0 * mm, 0.0, TOP_Z_MM)
    _fill_disk(stadium, CX - 28.0 * mm, CY, 12.0 * mm, TOP_Z_MM)
    _fill_disk(stadium, CX + 28.0 * mm, CY, 12.0 * mm, TOP_Z_MM)
    scenes.append(("stadium", stadium))

    c_shape = _blank()
    _fill_box(c_shape, 32, 24, 88, 66, TOP_Z_MM)
    _fill_box(c_shape, 50, 36, 88, 54, 0)
    scenes.append(("c-shape", c_shape))

    plus = _blank()
    _fill_box(plus, 52, 22, 68, 68, TOP_Z_MM)
    _fill_box(plus, 32, 38, 88, 52, TOP_Z_MM)
    scenes.append(("plus", plus))

    pentagon = _blank()
    _fill_polygon(pentagon, _regular_polygon(CX, CY, 35.0 * mm, 5, -math.pi / 2), TOP_Z_MM)
    scenes.append(("pentagon", pentagon))

    parallelogram = _blank()
    _fill_polygon(
        parallelogram,
        [(28.0, 32.0), (86.0, 32.0), (98.0, 58.0), (40.0, 58.0)],
        TOP_Z_MM,
    )
    scenes.append(("parallelogram", parallelogram))

    trapezoid = _blank()
    _fill_polygon(
        trapezoid,
        [(42.0, 28.0), (78.0, 28.0), (96.0, 62.0), (24.0, 62.0)],
        TOP_Z_MM,
    )
    scenes.append(("trapezoid", trapezoid))

    chevron = _blank()
    _fill_polygon(
        chevron,
        [
            (60.0, 72.0),
            (26.0, 22.0),
            (42.0, 22.0),
            (60.0, 52.0),
            (78.0, 22.0),
            (94.0, 22.0),
        ],
        TOP_Z_MM,
    )
    scenes.append(("chevron", chevron))

    octagon = _blank()
    _fill_polygon(octagon, _regular_polygon(CX, CY, 35.0 * mm, 8, math.pi / 8), TOP_Z_MM)
    scenes.append(("octagon", octagon))

    tee = _blank()
    _fill_box(tee, 28, 24, 92, 38, TOP_Z_MM)
    _fill_box(tee, 52, 38, 68, 72, TOP_Z_MM)
    scenes.append(("t-shape", tee))

    u_shape = _blank()
    _fill_box(u_shape, 32, 28, 88, 70, TOP_Z_MM)
    _fill_box(u_shape, 46, 28, 74, 56, 0)
    scenes.append(("u-shape", u_shape))

    kite = _blank()
    _fill_polygon(kite, [(60.0, 16.0), (82.0, 40.0), (60.0, 74.0), (38.0, 40.0)], TOP_Z_MM)
    scenes.append(("kite", kite))

    house = _blank()
    _fill_box(house, 38, 42, 82, 72, TOP_Z_MM)
    _fill_polygon(house, [(38.0, 42.0), (82.0, 42.0), (60.0, 18.0)], TOP_Z_MM)
    scenes.append(("house", house))

    arrow = _blank()
    _fill_box(arrow, 24, 40, 70, 52, TOP_Z_MM)
    _fill_polygon(arrow, [(66.0, 26.0), (98.0, 46.0), (66.0, 66.0)], TOP_Z_MM)
    scenes.append(("arrow", arrow))

    star = _blank()
    _fill_polygon(
        star,
        _star_vertices(CX, CY, 38.0 * mm, 20.0 * mm, 5, -math.pi / 2),
        TOP_Z_MM,
    )
    scenes.append(("star-5", star))

    annulus = _blank()
    _fill_disk(annulus, CX, CY, 38.0 * mm, TOP_Z_MM)
    _fill_disk(annulus, CX, CY, 18.0 * mm, 0)
    scenes.append(("annulus", annulus))

    crescent = _blank()
    _fill_disk(crescent, CX, CY, 38.0 * mm, TOP_Z_MM)
    _fill_disk(crescent, CX + 14.0 * mm, CY, 30.0 * mm, 0)
    scenes.append(("crescent", crescent))

    stadium_v = _blank()
    _fill_rotated_box(stadium_v, CX, CY, 12.0 * mm, 28.0 * mm, 0.0, TOP_Z_MM)
    _fill_disk(stadium_v, CX, CY - 28.0 * mm, 12.0 * mm, TOP_Z_MM)
    _fill_disk(stadium_v, CX, CY + 28.0 * mm, 12.0 * mm, TOP_Z_MM)
    scenes.append(("stadium-vertical", stadium_v))

    rhombus = _blank()
    _fill_polygon(
        rhombus,
        [(60.0, 22.0), (94.0, 45.0), (60.0, 68.0), (26.0, 45.0)],
        TOP_Z_MM,
    )
    scenes.append(("rhombus", rhombus))

    hammer = _blank()
    _fill_box(hammer, 28, 22, 92, 38, TOP_Z_MM)
    _fill_box(hammer, 53, 38, 67, 76, TOP_Z_MM)
    scenes.append(("hammer-tool", hammer))

    wrench = _blank()
    _fill_box(wrench, 36, 40, 88, 52, TOP_Z_MM)
    _fill_disk(wrench, 34.0, 46.0, 16.0, TOP_Z_MM)
    _fill_box(wrench, 16, 40, 36, 52, 0)
    scenes.append(("wrench-tool", wrench))

    monkeyspanner = _blank()
    _fill_box(monkeyspanner, 36, 40, 92, 54, TOP_Z_MM)
    _fill_disk(monkeyspanner, 32.0, 47.0, 16.0, TOP_Z_MM)
    _fill_disk(monkeyspanner, 32.0, 47.0, 7.0, 0)
    scenes.append(("monkeyspanner-tool", monkeyspanner))

    screwdriver = _blank()
    _fill_box(screwdriver, 22, 38, 52, 54, TOP_Z_MM)
    _fill_box(screwdriver, 52, 42, 98, 50, TOP_Z_MM)
    scenes.append(("screwdriver-tool", screwdriver))

    pliers = _blank()
    _fill_box(pliers, 24, 40, 46, 52, TOP_Z_MM)
    _fill_polygon(pliers, [(44.0, 46.0), (92.0, 32.0), (86.0, 40.0), (44.0, 48.0)], TOP_Z_MM)
    _fill_polygon(pliers, [(44.0, 46.0), (92.0, 60.0), (86.0, 52.0), (44.0, 44.0)], TOP_Z_MM)
    scenes.append(("pliers-tool", pliers))

    bolt = _blank()
    _fill_polygon(bolt, _regular_polygon(34.0, 45.0, 14.0, 6, 0.0), TOP_Z_MM)
    _fill_box(bolt, 34, 40, 86, 50, TOP_Z_MM)
    scenes.append(("bolt-tool", bolt))

    nail = _blank()
    _fill_box(nail, 20, 32, 28, 58, TOP_Z_MM)
    _fill_box(nail, 28, 40, 100, 50, TOP_Z_MM)
    scenes.append(("nail-tool", nail))

    mug = _blank()
    _fill_disk(mug, 54.0, 45.0, 24.0, TOP_Z_MM)
    _fill_ellipse(mug, 78.0, 45.0, 10.0, 15.0, TOP_Z_MM)
    _fill_ellipse(mug, 77.0, 45.0, 5.0, 9.0, 0)
    scenes.append(("mug-handle", mug))

    scissors = _blank()
    _fill_ellipse(scissors, 30.0, 34.0, 11.0, 9.0, TOP_Z_MM)
    _fill_ellipse(scissors, 30.0, 34.0, 6.0, 5.0, 0)
    _fill_ellipse(scissors, 30.0, 56.0, 11.0, 9.0, TOP_Z_MM)
    _fill_ellipse(scissors, 30.0, 56.0, 6.0, 5.0, 0)
    _fill_box(scissors, 38, 42, 54, 48, TOP_Z_MM)
    _fill_polygon(scissors, [(52.0, 43.0), (96.0, 41.0), (52.0, 46.0)], TOP_Z_MM)
    _fill_polygon(scissors, [(52.0, 45.0), (96.0, 49.0), (52.0, 48.0)], TOP_Z_MM)
    scenes.append(("scissors-tool", scissors))

    knife = _blank()
    _fill_box(knife, 22, 39, 52, 51, TOP_Z_MM)
    _fill_polygon(knife, [(52.0, 39.0), (98.0, 42.0), (92.0, 51.0), (52.0, 51.0)], TOP_Z_MM)
    scenes.append(("knife-tool", knife))

    dumbbell = _blank()
    _fill_box(dumbbell, 22, 28, 42, 62, TOP_Z_MM)
    _fill_box(dumbbell, 78, 28, 98, 62, TOP_Z_MM)
    _fill_box(dumbbell, 42, 40, 78, 50, TOP_Z_MM)
    scenes.append(("dumbbell", dumbbell))

    fork = _blank()
    _fill_box(fork, 20, 42, 68, 48, TOP_Z_MM)
    _fill_box(fork, 68, 36, 94, 54, TOP_Z_MM)
    _fill_box(fork, 74, 40, 94, 43, 0)
    _fill_box(fork, 74, 47, 94, 50, 0)
    scenes.append(("fork-tool", fork))

    spoon = _blank()
    _fill_box(spoon, 22, 43, 68, 47, TOP_Z_MM)
    _fill_ellipse(spoon, 80.0, 45.0, 15.0, 10.0, TOP_Z_MM)
    scenes.append(("spoon-tool", spoon))

    h_beam = _blank()
    _fill_box(h_beam, 32, 26, 44, 64, TOP_Z_MM)
    _fill_box(h_beam, 76, 26, 88, 64, TOP_Z_MM)
    _fill_box(h_beam, 44, 40, 76, 50, TOP_Z_MM)
    scenes.append(("h-beam", h_beam))

    bracket_z = _blank()
    _fill_box(bracket_z, 28, 26, 60, 38, TOP_Z_MM)
    _fill_box(bracket_z, 48, 38, 60, 56, TOP_Z_MM)
    _fill_box(bracket_z, 48, 56, 88, 68, TOP_Z_MM)
    scenes.append(("bracket-z", bracket_z))

    key = _blank()
    _fill_disk(key, 35.0, 45.0, 14.0, TOP_Z_MM)
    _fill_disk(key, 35.0, 45.0, 5.0, 0)
    _fill_box(key, 48, 42, 88, 48, TOP_Z_MM)
    _fill_box(key, 76, 48, 82, 54, TOP_Z_MM)
    _fill_box(key, 84, 48, 88, 56, TOP_Z_MM)
    scenes.append(("key-tool", key))

    bottle = _blank()
    _fill_disk(bottle, 50.0, 45.0, 24.0, TOP_Z_MM)
    _fill_box(bottle, 72, 40, 92, 50, TOP_Z_MM)
    scenes.append(("bottle", bottle))

    hook = _blank()
    _fill_box(hook, 32, 20, 44, 60, TOP_Z_MM)
    _fill_disk(hook, 52.0, 56.0, 20.0, TOP_Z_MM)
    _fill_disk(hook, 52.0, 56.0, 9.0, 0)
    _fill_box(hook, 44, 20, 75, 56, 0)
    _fill_box(hook, 60, 44, 72, 56, TOP_Z_MM)
    scenes.append(("hook-tool", hook))

    stapler = _blank()
    _fill_box(stapler, 26, 36, 76, 54, TOP_Z_MM)
    _fill_polygon(stapler, [(76.0, 36.0), (96.0, 45.0), (76.0, 54.0)], TOP_Z_MM)
    scenes.append(("stapler", stapler))

    hex_nut = _blank()
    _fill_polygon(hex_nut, _regular_polygon(CX, CY, 30.0 * mm, 6, 0.0), TOP_Z_MM)
    _fill_disk(hex_nut, CX, CY, 13.0 * mm, 0)
    scenes.append(("hex-nut", hex_nut))

    wide = _blank()
    _fill_box(wide, 0, 0, IMAGE_WIDTH, IMAGE_HEIGHT, TOP_Z_MM)
    scenes.append(("too-wide", wide))

    return scenes


def _contact_sheet(
    tiles: list[tuple[str, bytearray, int, int]],
    out_path: Path,
    columns: int,
    step: int = 4,
) -> None:
    if not tiles:
        return
    _, _, tw, th = tiles[0]
    cell_w = tw // step
    cell_h = th // step
    rows = (len(tiles) + columns - 1) // columns
    width = columns * cell_w
    height = rows * cell_h
    rgb = bytearray(width * height * 3)
    for index, (_title, tile, src_w, src_h) in enumerate(tiles):
        row, col = divmod(index, columns)
        ox = col * cell_w
        oy = row * cell_h
        for y in range(cell_h):
            src_y = min(y * step, src_h - 1)
            for x in range(cell_w):
                src_x = min(x * step, src_w - 1)
                src = (src_y * src_w + src_x) * 3
                dst = ((oy + y) * width + ox + x) * 3
                rgb[dst : dst + 3] = tile[src : src + 3]
    _write_png(out_path, width, height, rgb)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        type=Path,
        default=ROOT / "artifacts" / "grasp-preview",
        help="directory for png/svg (gitignored artifacts/ by default)",
    )
    args = parser.parse_args()
    scenes = build_scenes()
    written: list[Path] = []
    tiles: list[tuple[str, bytearray, int, int]] = []
    for title, depth in scenes:
        hypotheses = propose_grasps(_region(depth))
        _print_table(title, hypotheses)
        png_path, tile, tw, th = _render(depth, hypotheses, title, args.out)
        written.append(png_path)
        tiles.append((title, tile, tw, th))

    sheet = args.out / "catalog-sheet.png"
    _contact_sheet(tiles, sheet, columns=6)
    written.append(sheet)

    print(f"\n{len(scenes)} shapes")
    print("\nWrote:")
    for path in written:
        print(f"  {path}")
    print("Open the SVG for labels. Tinted regions are convex pieces; maroon is hull-masked.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
