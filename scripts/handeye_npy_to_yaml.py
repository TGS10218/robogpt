#!/usr/bin/env python3
"""Hand-eye `.npy` 4x4 동차행렬 → 메타데이터 포함 YAML (Phase 1.5).

캘리브레이션을 **계산하지 않습니다.** 이미 딴 결과를 저장소 계약 형식으로 옮기기만
합니다. 원시 `.npy`는 커밋하지 않고 sha256만 남깁니다 (AGENTS.md 운영 자산 규칙).

    python3 scripts/handeye_npy_to_yaml.py T_gripper2camera.npy \
        --mount eye-in-hand --samples 20 --translation-units millimeter \
        --out config/calibration/handeye_gripper2camera.yaml

stdlib + numpy만 씁니다. PyYAML을 요구하지 않도록 YAML을 직접 씁니다.
"""

import argparse
import hashlib
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

CAMERA_PROFILE = Path("config/camera/d435i.yaml")
# 채집 시 기록하지 못한 메타. 추측값 대신 이 문자열을 남겨 "모른다"를 명시한다 —
# 빈 값이나 0은 나중에 실측치로 오해된다.
_UNRECORDED = "unrecorded  # 채집 시 기록되지 않음"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


# eye-in-hand 은 그리퍼에 붙은 카메라라 오프셋이 cm 단위이고, eye-to-hand 라도
# M0609 작업 반경(약 900mm) 밖에 카메라를 두지 않는다. 10m 를 넘는 평행이동은
# 어떤 배치로도 나오지 않으므로 단위를 잘못 적은 것이다.
IMPLAUSIBLE_METERS = 10.0
# 반대 방향 실수: meter 값에 millimeter 라벨을 붙이면 1mm 도 안 되는 오프셋이 된다.
IMPLAUSIBLE_MILLIMETERS = 1.0


def implausible_translation(units: str, translation: Sequence[float]) -> str | None:
    """단위 라벨과 평행이동 크기가 어긋나면 이유를, 아니면 None.

    회전은 det(R) 로 검사하면서 단위는 사람이 적는 대로 믿으면, 라벨 하나가
    틀렸을 때 좌표가 1000배 어긋난 채로 조용히 흘러간다. 크기로 교차 검사한다.
    """
    largest = max((abs(float(value)) for value in translation), default=0.0)
    if units == "meter" and largest > IMPLAUSIBLE_METERS:
        return (
            f"평행이동 최대 {largest:.3f} m 는 hand-eye 배치로 나올 수 없습니다 "
            f"(> {IMPLAUSIBLE_METERS:g} m). --translation-units millimeter 를 "
            "적으려던 것이 아닌지 확인하세요."
        )
    if units == "millimeter" and 0.0 < largest < IMPLAUSIBLE_MILLIMETERS:
        return (
            f"평행이동 최대 {largest:.6f} mm 는 hand-eye 배치로 나올 수 없습니다 "
            f"(< {IMPLAUSIBLE_MILLIMETERS:g} mm). --translation-units meter 를 "
            "적으려던 것이 아닌지 확인하세요."
        )
    return None


def camera_profile_lines() -> list[str]:
    """추적 중인 카메라 프로파일을 그대로 인용한다 (실값 변경 금지 대상)."""
    if not CAMERA_PROFILE.is_file():
        return ["    color_profile: UNKNOWN", "    depth_profile: UNKNOWN"]
    color = depth = "UNKNOWN"
    for line in CAMERA_PROFILE.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("color_profile:"):
            color = stripped.split(":", 1)[1].strip()
        elif stripped.startswith("depth_profile:"):
            depth = stripped.split(":", 1)[1].strip()
    return [f"    color_profile: {color}", f"    depth_profile: {depth}"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("npy", type=Path, help="4x4 동차행렬 .npy")
    parser.add_argument("--out", type=Path, required=True, help="출력 YAML 경로")
    parser.add_argument(
        "--mount",
        required=True,
        choices=("eye-in-hand", "eye-to-hand"),
        help="채집 방식",
    )
    parser.add_argument("--samples", type=int, required=True, help="사용한 포즈 샘플 수")
    parser.add_argument(
        "--translation-units",
        required=True,
        choices=("millimeter", "meter"),
        help=".npy 평행이동의 단위. 기본값을 두지 않는다 — 틀리면 좌표가 1000배 어긋난다",
    )
    parser.add_argument(
        "--residual-mm",
        type=float,
        default=None,
        help="재투영 잔차 (mm). 채집 시 기록하지 못했으면 생략한다 — 추측값을 넣지 않는다",
    )
    parser.add_argument(
        "--frames",
        default="gripper->camera",
        help='변환 방향. 기본은 튜토리얼 산출물과 같은 "gripper->camera"',
    )
    parser.add_argument("--note", default="", help="한 줄 비고 (선택)")
    args = parser.parse_args()

    try:
        import numpy as np
    except ImportError:
        print("numpy가 필요합니다. vision 컨테이너 안에서 실행하세요.", file=sys.stderr)
        return 2

    if not args.npy.is_file():
        print(f"파일이 없습니다: {args.npy}", file=sys.stderr)
        return 2

    matrix = np.load(args.npy)
    if matrix.shape != (4, 4):
        print(f"4x4가 아닙니다: {matrix.shape}. 변환하지 않습니다.", file=sys.stderr)
        return 2

    bottom = matrix[3]
    if not np.allclose(bottom, [0.0, 0.0, 0.0, 1.0], atol=1e-6):
        print(f"마지막 행이 [0,0,0,1]이 아닙니다: {bottom}. 동차행렬이 아닙니다.", file=sys.stderr)
        return 2

    rotation = matrix[:3, :3]
    should_be_identity = rotation @ rotation.T
    if not np.allclose(should_be_identity, np.eye(3), atol=1e-4):
        print("회전 블록이 직교하지 않습니다. 캘리브레이션이 수렴하지 않았습니다.", file=sys.stderr)
        return 2
    determinant = float(np.linalg.det(rotation))
    if abs(determinant - 1.0) > 1e-3:
        print(f"det(R) = {determinant:.6f} (1이어야 함). 변환하지 않습니다.", file=sys.stderr)
        return 2

    unit_problem = implausible_translation(args.translation_units, matrix[:3, 3])
    if unit_problem is not None:
        print(unit_problem, file=sys.stderr)
        print("변환하지 않습니다. 값이 아니라 단위 라벨을 확인하세요.", file=sys.stderr)
        return 2

    rows = ["      - [" + ", ".join(f"{value: .9f}" for value in row) + "]" for row in matrix]
    lines = [
        "# Hand-eye 캘리브레이션 결과 — Phase 1.5 실측.",
        "#",
        "# 이 값은 운영 자산이다. 더미 행렬로 덮지 않는다 (AGENTS.md).",
        "# 카메라 프로파일이 바뀌면 이 결과는 무효다 — config/camera/d435i.yaml 변경 금지.",
        "# 원시 .npy는 커밋하지 않는다. 아래 sha256과 보관 위치로만 추적한다.",
        "handeye:",
        f"  frames: {args.frames}",
        f"  mount: {args.mount}",
        "  units:",
        f"    translation: {args.translation_units}",
        "    rotation: rotation_matrix",
        "  transform:",
        "    matrix_4x4:",
        *rows,
        "  provenance:",
        f"    captured_at: {datetime.now(UTC).strftime('%Y-%m-%dT%H:%M:%SZ')}",
        f"    samples: {args.samples}",
        f"    residual_mm: {args.residual_mm if args.residual_mm is not None else _UNRECORDED}",
        f"    source_npy_sha256: {sha256(args.npy)}",
        f"    source_npy_name: {args.npy.name}",
        "    source_npy_location: TODO  # 레포 밖 보관 위치를 적을 것",
        "  camera_profile:",
        *camera_profile_lines(),
    ]
    if args.note:
        lines.append(f"  note: {args.note}")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"기록: {args.out}")
    print(f"  det(R) = {determinant:.9f}")
    print("  source_npy_location 을 채운 뒤 커밋하세요.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
