#!/usr/bin/env python3
"""Shrink a UI screenshot before it goes into the repository.

Why this exists
    Milestone screenshots are how the presentation shows "step N looked like
    this". They are worth keeping in git — unlike raw camera captures, which
    AGENTS.md keeps out — but a 4K PNG straight from a phone or a retina
    display is several megabytes, and git keeps every version of it forever.

    This resizes to a readable width, drops the metadata a screenshot carries
    (device model, timestamps, sometimes location), and re-encodes.

What it will not do
    It refuses to write a file larger than the budget instead of quietly
    committing a heavy image. If a screenshot cannot fit, crop it to the part
    that actually shows the milestone rather than raising the budget.

Requires Pillow, which is not a project dependency — this is a one-off authoring
tool, not something CI or the runtime needs:

    pip install Pillow
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

DEFAULT_MAX_WIDTH = 1400
DEFAULT_BUDGET_KB = 400


def compress(
    source: Path, destination: Path, *, max_width: int, budget_kb: int, quality: int
) -> int:
    try:
        from PIL import Image
    except ImportError:  # pragma: no cover - depends on the author's machine
        raise SystemExit(
            "Pillow is required: pip install Pillow\n"
            "(alternatives: `magick in.png -resize 1400x -strip out.png`, "
            "or macOS `sips -Z 1400 in.png --out out.png`)"
        ) from None

    with Image.open(source) as image:
        # Re-saving through a fresh image drops EXIF: a screenshot can carry the
        # device model and, on some phones, a location.
        converted = image.convert("RGB")
        if converted.width > max_width:
            height = round(converted.height * max_width / converted.width)
            converted = converted.resize((max_width, height), Image.LANCZOS)

        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.suffix.lower() in {".jpg", ".jpeg"}:
            converted.save(destination, "JPEG", quality=quality, optimize=True)
        else:
            converted.save(destination, "PNG", optimize=True)

    size_kb = destination.stat().st_size // 1024
    if size_kb > budget_kb:
        destination.unlink()
        raise SystemExit(
            f"{destination.name} would be {size_kb}KB, over the {budget_kb}KB budget.\n"
            "Crop to the part that shows the milestone, or save as .jpg instead of .png.\n"
            "Do not raise the budget to fit a full-page capture."
        )
    return size_kb


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="the screenshot as captured")
    parser.add_argument(
        "destination",
        type=Path,
        help="where it goes, e.g. inbox/주제/마일스톤-스크린샷/2026-09-02_phase1_관제화면.png",
    )
    parser.add_argument("--max-width", type=int, default=DEFAULT_MAX_WIDTH)
    parser.add_argument("--budget-kb", type=int, default=DEFAULT_BUDGET_KB)
    parser.add_argument("--quality", type=int, default=82, help="JPEG only")
    args = parser.parse_args(argv)

    if not args.source.is_file():
        raise SystemExit(f"not a file: {args.source}")

    before_kb = args.source.stat().st_size // 1024
    after_kb = compress(
        args.source,
        args.destination,
        max_width=args.max_width,
        budget_kb=args.budget_kb,
        quality=args.quality,
    )
    print(f"{args.source.name}: {before_kb}KB -> {after_kb}KB  ({args.destination})")
    print("메타데이터(기기 모델·촬영 시각 등)는 제거됐습니다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
