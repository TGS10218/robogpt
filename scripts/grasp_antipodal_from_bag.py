#!/usr/bin/env python3
"""Antipodal (in-object circle / 180°) grasp harness. Not production.

``geometry.py`` 는 바꾸지 않는다. PCA 수직선 대신 occupancy 안 점(골격)에서
양쪽 180° 레이가 경계에 닿는 직경을 고른다. bag · 골든 · 책상 제거는
``scripts/grasp_from_bag.py`` 와 같다.

CI 에 bag 이 없다. 합성 occupancy 는
``tests/test_grasp_antipodal_from_bag.py``.

사용::

    python3 scripts/grasp_antipodal_from_bag.py \\
      --bag ~/rokey_bags/rokey_p2_phase15_tools_A1_20260903_2025 \\
      --golden tests/fixtures/golden \\
      --depth-scale 0.001 \\
      --out /tmp/grasp-antipodal-a1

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
ANGLE_STEP_DEG = 10.0
RAY_STEP_CELLS = 0.2
MAX_RAY_CELLS = 48.0
BALANCE_MIN = 0.55
MAX_KEEP = 32
MAX_DRAW = 8
CIRCLE_CYAN = (80, 220, 255)
CIRCLE_DIM = (40, 120, 150)
CONTACT_WHITE = (250, 250, 255)
CENTER_YELLOW = (255, 220, 70)


def _load_skel() -> Any:
    path = ROOT / "scripts" / "grasp_skeleton_from_bag.py"
    name = "rokey_grasp_skeleton_from_bag"
    loaded = sys.modules.get(name)
    if loaded is not None:
        return loaded
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load grasp_skeleton_from_bag")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


SKEL = _load_skel()
CELL_PX = SKEL.CELL_PX
CHAMFER_ORTHO = SKEL.CHAMFER_ORTHO


@dataclass(frozen=True)
class AntipodalGrasp:
    cell: tuple[int, int]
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


Cell = tuple[int, int]


def _in_occupied(occupied: set[Cell] | frozenset[Cell], x: float, y: float) -> bool:
    return (math.floor(x), math.floor(y)) in occupied


def ray_exit(
    occupied: set[tuple[int, int]] | frozenset[tuple[int, int]],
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
    occupied: set[tuple[int, int]] | frozenset[tuple[int, int]], voxel_m: float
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


def search_antipodal(
    occupied: set[tuple[int, int]] | frozenset[tuple[int, int]],
    *,
    voxel_m: float,
    max_aperture_m: float,
    skeleton: set[tuple[int, int]] | frozenset[tuple[int, int]] | None = None,
    endpoints: set[tuple[int, int]] | frozenset[tuple[int, int]] = frozenset(),
    distance: Mapping[tuple[int, int], int] | None = None,
    min_dt: int | None = None,
) -> list[AntipodalGrasp]:
    """Every skeleton (or interior) cell × 180° diameters. Rank by quality."""

    if not occupied:
        return []
    if skeleton is None:
        skel_result = SKEL.skeletonize(set(occupied))
        skeleton = skel_result.skeleton
        endpoints = skel_result.endpoints
        distance = skel_result.distance
    if min_dt is None:
        min_dt = CHAMFER_ORTHO * 2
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
    return found[:MAX_KEEP]


def _outward_clear(
    occupied: set[tuple[int, int]] | frozenset[tuple[int, int]],
    contact: tuple[float, float],
    direction: tuple[float, float],
) -> bool:
    """One cell past the contact, along the ray, must be free (finger pad)."""

    x = contact[0] + direction[0] * 0.75
    y = contact[1] + direction[1] * 0.75
    return not _in_occupied(occupied, x, y)


def as_hypothesis(grasp: AntipodalGrasp, z_m: float, geo: Any) -> Any:
    close = (math.cos(grasp.theta), math.sin(grasp.theta), 0.0)
    major = (-math.sin(grasp.theta), math.cos(grasp.theta), 0.0)
    approach = (0.0, 0.0, 1.0)
    xyzw = geo._orthonormal_pose(close, major, approach)
    if xyzw is None:
        xyzw = (0.0, 0.0, 0.0, 1.0)
    GraspHypothesis = sys.modules["rokey_p2_vision.grasp.types"].GraspHypothesis
    return GraspHypothesis(
        xyz=(grasp.center[0], grasp.center[1], z_m),
        xyzw=xyzw,
        width_m=grasp.width_m,
        quality=min(1.0, grasp.quality),
    )


def _put(
    rgb: bytearray, width: int, height: int, x: int, y: int, color: tuple[int, int, int]
) -> None:
    SKEL._put(rgb, width, height, x, y, color)


def _stamp_px(
    rgb: bytearray,
    width: int,
    height: int,
    x: int,
    y: int,
    color: tuple[int, int, int],
    half: int,
) -> None:
    for dy in range(-half, half + 1):
        for dx in range(-half, half + 1):
            _put(rgb, width, height, x + dx, y + dy, color)


def overlay_circles(
    rgb: bytearray,
    *,
    width: int,
    height: int,
    occupied: set[tuple[int, int]] | frozenset[tuple[int, int]],
    grasps: Sequence[AntipodalGrasp],
    voxel_m: float,
) -> None:
    if not occupied:
        return
    xs = [c[0] for c in occupied]
    ys = [c[1] for c in occupied]
    x0, y0 = min(xs) - 1, min(ys) - 1

    def cell_px(cx: float, cy: float) -> tuple[int, int]:
        return (
            int(round((cx / voxel_m - x0) * CELL_PX)),
            int(round((cy / voxel_m - y0) * CELL_PX)),
        )

    for rank, grasp in enumerate(grasps[:MAX_DRAW]):
        color = CIRCLE_CYAN if rank == 0 else CIRCLE_DIM
        radius_px = max(2, int(round((grasp.width_m / 2.0) / voxel_m * CELL_PX)))
        mx, my = cell_px(grasp.center[0], grasp.center[1])
        for deg in range(0, 360, 3):
            rad = math.radians(deg)
            _put(
                rgb,
                width,
                height,
                int(round(mx + radius_px * math.cos(rad))),
                int(round(my + radius_px * math.sin(rad))),
                color,
            )
        p1 = cell_px(*grasp.c1)
        p2 = cell_px(*grasp.c2)
        _line(rgb, width, height, p1[0], p1[1], p2[0], p2[1], color)
        if rank == 0:
            _stamp_px(rgb, width, height, mx, my, CENTER_YELLOW, 2)
            _stamp_px(rgb, width, height, p1[0], p1[1], CONTACT_WHITE, 2)
            _stamp_px(rgb, width, height, p2[0], p2[1], CONTACT_WHITE, 2)


def _line(
    rgb: bytearray,
    width: int,
    height: int,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    color: tuple[int, int, int],
) -> None:
    dx = abs(x1 - x0)
    dy = abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx - dy
    x, y = x0, y0
    while True:
        _put(rgb, width, height, x, y, color)
        if x == x1 and y == y1:
            break
        e2 = 2 * err
        if e2 > -dy:
            err -= dy
            x += sx
        if e2 < dx:
            err += dx
            y += sy


def format_grasp_line(index: int, grasp: AntipodalGrasp) -> str:
    return (
        f"  {index} q={grasp.quality:.4f} w={grasp.width_m:.4f} "
        f"bal={grasp.balance:.3f} com={grasp.com_prox:.3f} "
        f"xy=({grasp.center[0]:.4f},{grasp.center[1]:.4f}) "
        f"deg={math.degrees(grasp.theta):.0f} cell={grasp.cell}"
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
    return parser.parse_args(argv)


def _load_bag() -> Any:
    path = ROOT / "scripts" / "grasp_from_bag.py"
    spec = importlib.util.spec_from_file_location("rokey_grasp_from_bag", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load grasp_from_bag")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    bag = _load_bag()
    scale = bag.require_depth_scale(args.depth_scale)
    voxel_m = bag.TABLE_VOXEL_M if args.voxel_m is None else args.voxel_m
    voxel_m = bag.require_voxel_m(voxel_m)
    bag.GEO.VOXEL_LEAF_M = voxel_m
    golden_paths = bag.list_golden_paths(args.golden)
    jobs = bag.load_jobs(golden_paths, detection_id=args.detection_id, label=args.label)
    stamps = tuple(target_ns for _path, _frame, target_ns, _dets in jobs)
    need_color = args.out is not None
    frames = bag.read_aligned_frames(args.bag, stamps, need_color=need_color)
    print(f"bag: {args.bag}")
    print(f"golden: {args.golden} ({len(jobs)} frame(s))")
    print(f"depth_scale={scale} voxel_m={voxel_m} occupancy_fill={args.occupancy_fill}")
    print("geometry.py unchanged; antipodal diameter is harness-only")
    geo = bag.GEO
    max_aperture = float(geo.GRIPPER_MAX_APERTURE_M)
    for path, _frame, target_ns, detections in jobs:
        depth, intrinsics, color_rgb = frames[target_ns]
        print(f"frame {path.name} stamp={bag.format_stamp_ns(target_ns)}")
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
            grasps = search_antipodal(
                occupied,
                voxel_m=voxel_m,
                max_aperture_m=max_aperture,
                skeleton=skel.skeleton,
                endpoints=skel.endpoints,
                distance=skel.distance,
            )
            print(
                f"  detection {label} {det_id} points={len(sampled)} "
                f"faces={faces} antipodal={len(grasps)}"
            )
            if removal is not None:
                for line in bag.format_table_report(removal):
                    print(line)
            print(SKEL.format_skeleton_line(skel, voxel_m=voxel_m, faces=faces))
            for index, grasp in enumerate(grasps[:MAX_DRAW], start=1):
                print(format_grasp_line(index, grasp))
            if not grasps:
                print("    (empty list — no fabricated pose)")
            if args.out is None:
                continue
            if color_rgb is None:
                raise SystemExit("--out 인데 color 프레임이 없습니다")
            out_root = args.out.expanduser()
            if out_root.suffix.lower() == ".png":
                out_root = out_root.with_suffix("")
            out_dir = out_root / path.stem
            stem = bag.file_stem(label, det_id)
            w, h, top = SKEL.render_topdown(skel, show_dt=False)
            overlay_circles(
                top, width=w, height=h, occupied=occupied, grasps=grasps, voxel_m=voxel_m
            )
            top_path = out_dir / f"{stem}-antipodal.png"
            bag.write_png(top_path, w, h, top)
            dw, dh, dt_rgb = SKEL.render_topdown(skel, show_dt=True)
            overlay_circles(
                dt_rgb, width=dw, height=dh, occupied=occupied, grasps=grasps, voxel_m=voxel_m
            )
            dt_path = out_dir / f"{stem}-antipodal-dt.png"
            bag.write_png(dt_path, dw, dh, dt_rgb)
            z_of = SKEL.cell_median_z(geo, sampled, occupied)
            zs = list(z_of.values())
            fallback_z = sorted(zs)[len(zs) // 2] if zs else 0.4
            hyps = [
                as_hypothesis(item, z_of.get(item.cell, fallback_z), geo)
                for item in grasps[:MAX_DRAW]
            ]
            bag.render_preview(
                color_rgb=color_rgb,
                depth=work_depth,
                detection=detection,
                hypotheses=hyps,
                intrinsics=intrinsics,
            )
            for png_path in (top_path, dt_path):
                print(f"    wrote {png_path} (not for git)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
