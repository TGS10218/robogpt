#!/usr/bin/env python3
"""노란 보드 위 도구를 색 분할해 YOLO 라벨을 만든다.

## 왜 손으로 안 그렸나

`wide_val` 4장(실기 D435i 작업 시야)의 28박스를 만드는 데 썼다. 보드는 노랑,
도구는 파랑/검정이라 색 대비가 크다. 손으로 그린 박스보다 실루엣에 정확히
붙고, 사람마다 달라지지 않으며, **그림자가 섞이지 않는다** — 손으로 그리면
그림자를 넣을지 말지가 사람마다 달라져 조명이 바뀔 때 비교가 흔들린다.

## 무엇이 자동이고 무엇이 사람 몫인가

박스 위치는 자동이다. **클래스 이름은 사람이 붙인다.** 색만으로는 스패너와
몽키스패너를 구분할 수 없다. `--assign` 으로 blob 인덱스 → class_id 를 주고,
`--overlay` 로 이름이 그려진 그림을 받아 눈으로 확인한다.

blob 인덱스는 **면적 내림차순**이다. 배치가 바뀌면 순서도 바뀌므로 매번
overlay 로 확인한 뒤 assign 을 쓴다.

## 한계

- 도구가 서로 닿으면 한 블롭이 된다. `--expect` 개수 검사가 그것을 잡는다
- 보드 밖 어두운 구조물(로봇 베이스·케이블)은 보드 시작 x 를 추정해 잘라낸다.
  보드가 화면 왼쪽 끝까지 차면 `--board-x0` 로 직접 준다
- 노란 보드 이외의 배경에서는 임계값을 다시 잡아야 한다

## 사용

    # 1) 블롭을 보고 인덱스를 확인
    python3 scripts/train/label_from_color.py --images ~/datasets/tools_label_frames --overlay /tmp/ov

    # 2) 인덱스 → class_id 를 주고 라벨을 쓴다
    python3 scripts/train/label_from_color.py --images ~/datasets/tools_label_frames \\
        --labels ~/corecode/yolo_train/wide_val/labels \\
        --assign "A1=0:2,1:1,2:4,3:5,4:6,5:0,6:3" --overlay /tmp/ov
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

import cv2
import numpy as np

NAMES = ["bolt", "hammer", "monkeyspanner", "nail", "pliers", "screwdriver", "wrench"]


def find_blobs(path: Path, board_x0: int | None, min_area: int):
    bgr = cv2.imread(str(path))
    if bgr is None:
        raise SystemExit(f"이미지를 읽지 못했습니다: {path}")
    h, w = bgr.shape[:2]
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    hue, sat, val = (hsv[..., i].astype(int) for i in range(3))
    # 도구: 파랑 계열이거나 어두운 것. 보드(노랑)와 갈린다.
    mask = (((hue > 85) & (hue < 140) & (sat > 60)) | (val < 90)).astype(np.uint8)
    if board_x0 is None:
        board = ((hue > 10) & (hue < 45) & (sat > 30) & (val > 80)).astype(np.uint8)
        board_x0 = int(np.argmax(board.sum(axis=0) > h * 0.2))
    mask[:, : board_x0 + 10] = 0
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    count, _lab, stats, _c = cv2.connectedComponentsWithStats(mask, 8)
    blobs = []
    for i in range(1, count):
        x, y, bw, bh, area = stats[i]
        if area < min_area or bw > w * 0.92 or bh > h * 0.92:
            continue
        blobs.append((int(x), int(y), int(bw), int(bh), int(area)))
    blobs.sort(key=lambda b: -b[4])  # 면적 내림차순 — 인덱스의 근거
    return blobs, (w, h), board_x0, bgr


def parse_assign(spec: str) -> dict[str, dict[int, int]]:
    out: dict[str, dict[int, int]] = {}
    for chunk in filter(None, (c.strip() for c in spec.split(";"))):
        key, _, pairs = chunk.partition("=")
        out[key] = {int(a): int(b) for a, b in (p.split(":") for p in pairs.split(","))}
    return out


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--images", required=True)
    p.add_argument("--labels", help="생략하면 라벨을 쓰지 않고 블롭만 보고한다")
    p.add_argument("--overlay", help="박스를 그린 확인용 이미지를 쓸 디렉토리")
    p.add_argument("--assign", default="", help='"A1=0:2,1:1,...;A2=..." 형식')
    p.add_argument("--expect", type=int, default=7, help="프레임당 블롭 수 검사")
    p.add_argument("--board-x0", type=int, default=None)
    p.add_argument("--min-area", type=int, default=1200)
    args = p.parse_args()

    assign = parse_assign(args.assign)
    root = Path(args.images).expanduser()
    images = sorted(root.glob("*.png")) + sorted(root.glob("*.jpg"))
    if not images:
        raise SystemExit(f"이미지가 없습니다: {root}")
    if args.overlay:
        os.makedirs(args.overlay, exist_ok=True)

    failed = False
    for path in images:
        key = path.name[:2]
        blobs, (w, h), bx, bgr = find_blobs(path, args.board_x0, args.min_area)
        ok = len(blobs) == args.expect
        suffix = "" if ok else "  ← 개수 불일치"
        print(f"{path.name}  board_x0={bx}  블롭 {len(blobs)}개{suffix}")
        failed |= not ok
        amap = assign.get(key)
        if amap is not None and sorted(amap.values()) != list(range(len(NAMES))):
            raise SystemExit(f"{key}: assign 에 클래스 중복/누락이 있습니다")
        lines = []
        for i, (x, y, bw, bh, area) in enumerate(blobs):
            cls = amap.get(i) if amap else None
            label = NAMES[cls] if cls is not None else str(i)
            print(f"   [{i}] x={x:4d} y={y:4d} w={bw:4d} h={bh:4d} area={area:6d}  {label}")
            if cls is not None:
                lines.append(
                    f"{cls} {(x + bw / 2) / w:.6f} {(y + bh / 2) / h:.6f} {bw / w:.6f} {bh / h:.6f}"
                )
            if args.overlay:
                cv2.rectangle(bgr, (x, y), (x + bw, y + bh), (0, 0, 255), 3)
                cv2.putText(
                    bgr,
                    label,
                    (x + 4, max(y - 8, 22)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.9,
                    (0, 0, 255),
                    2,
                )
        if args.overlay:
            cv2.imwrite(str(Path(args.overlay).expanduser() / f"{path.stem}.jpg"), bgr)
        if args.labels and lines:
            out = Path(args.labels).expanduser() / f"{path.stem}.txt"
            out.write_text("\n".join(lines) + "\n")
            print(f"   → {out}  {len(lines)}박스")

    if failed:
        print("\n블롭 수가 기대와 다릅니다. 도구가 닿아 붙었거나 임계값이 안 맞습니다.")
        print("overlay 를 열어 확인하십시오. 라벨을 그대로 쓰면 안 됩니다.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
