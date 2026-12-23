#!/usr/bin/env python3
"""도구 7클래스 YOLO 재학습 — 작은 물체(배포 시야) 대응.

## 왜 다시 학습하나

2026-09-03 실기 채집에서 밝혀진 것: 기존 가중치(`427567a671c3+pt`)는 자기
test 셋에서 mAP50-95 0.99 지만 **교육장 작업대 시야(플라스틱 토이 공구)에서는
배치에 따라 0~6개**만 잡는다. 원인은 도메인 시프트가 아니라 **물체 크기**다.
같은 망치 이미지를 크기만 줄이면 bbox 대각 586px 에서 0.984 이던 것이 410px
에서 0.395 로 무너진다. 학습셋이 전부 "한 장에 도구 하나, 크게" 라서 작은
물체를 본 적이 없다. 클래스 문자열은 학습 names 계약이며 철제 공구가 아니다.
근거: inbox/주제/마스터PC-작업기록/2026-09-03_2049.

## 기존 학습과 무엇이 다른가

이전 run 도 `mosaic=1.0`, `scale=0.5` 였다. 증강을 켜는 것만으로는 부족했다.
아래 네 가지를 바꾼다.

- `scale` 0.5 → 0.9 : 축소 폭을 넓혀 저해상도 외형을 학습시킨다
- `close_mosaic` 10 → 0 : 이전에는 마지막 10 epoch 에서 mosaic 을 꺼서
  큰 물체 쪽으로 편향됐다. 끝까지 유지한다
- `multi_scale` 0.0 → 0.5 : 학습 중 입력 해상도를 흔든다
- `degrees` 0 → 15 : 보드 위 플라스틱 토이 공구는 임의 각도로 놓인다

## 검증셋이 바뀐다

기존 test(72장)는 근접 단일 도구라 배포 성능을 대변하지 못한다.
`data_tools_wide.yaml` 의 test 는 실기 D435i 교육장 작업대 시야 4장이다
(플라스틱 토이 공구). 각 A 촬영이 완전히 정적이라 배치당 한 프레임만
라벨링하면 된다(4 x 7 = 28박스).
**이 숫자가 지금까지 없던 값이다.**

## 사용

    python3 scripts/train/train_tools_yolo.py --data /yolo_train/data_tools_wide.yaml \\
        --git-sha "$(git rev-parse --short HEAD)"

컨테이너 안에서 돌린다(호스트에는 ultralytics 가 없다). `/yolo_train` 이
~/corecode/yolo_train 으로 마운트돼 있어야 한다. `--git-sha` 는 호스트에서
채워 넣는다 — 컨테이너에는 `.git` 이 없다(`resolve_git_sha` 참고).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
from collections.abc import Mapping
from pathlib import Path


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def resolve_git_sha(cli_value: str | None, environ: Mapping[str, str]) -> str:
    """어느 커밋으로 학습했는지. 못 찾으면 학습을 시작하지 않는다.

    이 스크립트는 컨테이너 안에서 돌고 마운트되는 것은 `/yolo_train` 과
    `scripts/train` 뿐이다. 저장소의 `.git` 이 없으므로 `git rev-parse` 는
    실패한다 — 2026-09-03 학습이 `identity.json` 에 `git_sha: "unknown"` 을
    남긴 이유다.

    빈 값을 쓰고 넘어가면 150 epoch 이 끝난 뒤에야 재현 추적이 비어 있는 것을
    안다. 그래서 학습 **전에** 확인하고, 없으면 시작하지 않는다. 호스트에서
    `--git-sha "$(git rev-parse --short HEAD)"` 로 주거나 `ROKEY_GIT_SHA` 로
    넘긴다.
    """
    for candidate in (cli_value, environ.get("ROKEY_GIT_SHA")):
        if candidate is not None and candidate.strip():
            return candidate.strip()
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], text=True).strip()
    except Exception:
        raise SystemExit(
            "git_sha 를 찾을 수 없습니다. 컨테이너 안에는 .git 이 없습니다.\n"
            '  호스트에서: --git-sha "$(git rev-parse --short HEAD)"\n'
            '  또는 docker run -e ROKEY_GIT_SHA="$(git rev-parse --short HEAD)"\n'
            "빈 값으로 학습하면 나온 가중치가 어느 커밋의 구성으로 만들어졌는지 "
            "되짚을 수 없습니다."
        ) from None


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser()
    p.add_argument("--data", default="/yolo_train/data_tools_wide.yaml")
    p.add_argument("--model", default="/yolo_train/Fruits/weights/yolo26n.pt")
    p.add_argument("--project", default="/yolo_train/runs")
    p.add_argument("--name", default="tools_yolo26n_small")
    p.add_argument("--epochs", type=int, default=150)
    # 배포 입력이 1280x720 이다. 640 으로 letterbox 하면 물체가 절반이 된다.
    # 960 이 4060(8GB)에서 batch 8 로 도는 상한이다. OOM 이면 batch 를 내린다.
    p.add_argument("--imgsz", type=int, default=960)
    p.add_argument("--batch", type=int, default=8)
    p.add_argument("--device", default="0")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument(
        "--git-sha",
        default=None,
        help="재현 추적용. 미지정 시 ROKEY_GIT_SHA, 그것도 없으면 git rev-parse. "
        "셋 다 실패하면 학습을 시작하지 않는다",
    )
    # 기본값은 현재 하드코딩과 같다. R-1 진단 런만 덮어쓴다
    # (docs/planning/operation-plan-2026-09-04.md §5).
    p.add_argument(
        "--scale",
        type=float,
        default=0.9,
        help="random affine 축소 폭. 기본 0.9 는 현재 학습과 같다",
    )
    p.add_argument(
        "--multi-scale",
        type=float,
        default=0.5,
        help="입력 해상도 흔들림 비율. 기본 0.5 는 현재 학습과 같다",
    )
    return p


def main() -> int:
    args = build_parser().parse_args()

    # 학습 전에 확인한다. 150 epoch 뒤에 빈 값을 발견하면 늦다.
    git_sha = resolve_git_sha(args.git_sha, os.environ)
    print(f"git_sha: {git_sha}")

    from ultralytics import YOLO

    model = YOLO(args.model)
    model.train(
        data=args.data,
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        device=args.device,
        seed=args.seed,
        deterministic=True,
        project=args.project,
        name=args.name,
        exist_ok=True,
        # --- 작은 물체 대응 (기존 run 과 다른 부분) ---
        scale=args.scale,
        close_mosaic=0,
        multi_scale=args.multi_scale,
        degrees=15.0,
        mosaic=1.0,
        translate=0.2,
        fliplr=0.5,
        flipud=0.0,
    )

    weights = Path(args.project) / args.name / "weights" / "best.pt"
    if not weights.exists():
        print(f"weights not found: {weights}")
        return 1

    digest = sha256(weights)
    meta = {
        "git_sha": git_sha,
        "weights": str(weights),
        "bytes": weights.stat().st_size,
        "sha256": digest,
        # models/MANIFEST.md 계약: <sha256 앞 12자>+<점 뺀 확장자>
        "model_version": f"{digest[:12]}+pt",
        "data": args.data,
        "imgsz": args.imgsz,
        "epochs": args.epochs,
        "scale": args.scale,
        "multi_scale": args.multi_scale,
    }
    out = weights.parent / "identity.json"
    out.write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    print(json.dumps(meta, indent=2, ensure_ascii=False))
    print()
    print("다음 할 일:")
    print(f"  1. models/MANIFEST.md 의 model_version 을 {meta['model_version']} 로 갱신")
    print("  2. ros2/rokey_p2_bringup/config/default.yaml 의 model_version 도 같이")
    print("  3. 가중치를 models 볼륨에 복사 후 컨테이너 안에서 sha256 재확인")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
