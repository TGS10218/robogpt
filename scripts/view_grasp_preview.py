#!/usr/bin/env python3
"""Paint grasp *results*. Does not call ``propose_grasps``.

``scripts/grasp_from_bag.py`` yields ``GraspPreviewItem`` (ROI rank-1
pieces overlay already in memory). This script only shows or writes those
buffers. Git 에 PNG 를 넣지 않는다.

    python3 scripts/view_grasp_preview.py \\
      --bag ~/rokey_bags/rokey_p2_phase15_tools_A1_20260903_2025 \\
      --golden tests/fixtures/golden \\
      --depth-scale 0.001 \\
      --one-per-label \\
      --display-dir /tmp/grasp-view-a1
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def load_bag() -> Any:
    path = ROOT / "scripts" / "grasp_from_bag.py"
    name = "rokey_grasp_from_bag"
    loaded = sys.modules.get(name)
    if loaded is not None:
        return loaded
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


BAG = load_bag()


def item_stem(item: Any) -> str:
    return BAG.file_stem(item.label, item.det_id)


def one_per_label(items: Sequence[Any]) -> list[Any]:
    """First result per label that has a grasp; otherwise the first empty."""

    order: list[str] = []
    chosen: dict[str, Any] = {}
    empty: dict[str, Any] = {}
    for item in items:
        if item.label not in order:
            order.append(item.label)
        if item.hypotheses:
            chosen.setdefault(item.label, item)
        else:
            empty.setdefault(item.label, item)
    out: list[Any] = []
    for label in order:
        picked = chosen.get(label, empty.get(label))
        if picked is not None:
            out.append(picked)
    return out


def write_item_png(item: Any, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{item_stem(item)}-pieces.png"
    BAG.write_png(path, item.pieces.width, item.pieces.height, item.pieces.rgb)
    return path


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bag", type=Path, required=True)
    parser.add_argument("--golden", type=Path, required=True)
    parser.add_argument("--depth-scale", type=float, required=True)
    parser.add_argument("--label", default="")
    parser.add_argument("--detection-id", default="")
    parser.add_argument("--no-table-remove", action="store_true")
    parser.add_argument("--voxel-m", type=float, default=None)
    parser.add_argument(
        "--one-per-label",
        action="store_true",
        help="라벨당 후보가 있는 첫 결과만. 없으면 빈 결과 하나",
    )
    parser.add_argument(
        "--display-dir",
        type=Path,
        default=None,
        help="이 디렉터리에 pieces PNG 를 쓴다. git 에 넣지 않음",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    collected = list(
        BAG.iter_preview_items(
            bag=args.bag,
            golden=args.golden,
            depth_scale=args.depth_scale,
            label=args.label,
            detection_id=args.detection_id,
            table_remove=not args.no_table_remove,
            voxel_m=args.voxel_m,
        )
    )
    items = one_per_label(collected) if args.one_per_label else collected
    print(f"view items={len(items)} (from {len(collected)} results)")
    for item in items:
        n = len(item.hypotheses)
        print(
            f"  {item.frame_name} {item.label} {item.det_id} "
            f"hypotheses={n} pieces={item.pieces.width}x{item.pieces.height}"
        )
        if args.display_dir is None:
            continue
        path = write_item_png(item, args.display_dir.expanduser())
        print(f"    display {path} (not for git)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
