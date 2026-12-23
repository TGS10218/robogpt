#!/usr/bin/env python3
"""골든 검출 JSON 비교기 (`tests/fixtures/README.md` §2·§3).

오프라인 회귀 도구다. 런타임·ROS 노드·API 경로가 아니다.

판정 (README §3, 값을 여기서 바꾸지 않는다):

1. 라벨 집합이 같다.
2. 같은 라벨끼리 매칭한 뒤 IoU >= 0.95.
3. |Δconfidence| <= 0.02.
4. 골든 `has_position == true` 인 샘플만 3D를 본다.

매칭은 **그리디**다 (IoU 내림차순으로 같은 라벨 쌍을 잡고, 이미 쓴 박스는
다시 쓰지 않는다). 헝가리안을 쓰지 않는 이유: 허용 IoU가 0.95라 한 박스가
두 후보와 동시에 그 문턱을 넘는 경우가 드물고, 프레임당 같은 라벨 수는
작다. scipy는 의존성에 없고, Munkres를 여기 복사하는 것은 비교기보다
큰 코드다. 애매한 교차 매칭이 실제로 나오면 비전 오너가 매칭 정책을
정한다 (README §5).

3D 수치 한도는 README가 채집 시점에 적기로 되어 있고, 아직 숫자가 없다.
한도를 여기서 정하지 않는다. 골든이 `has_position=true` 인데 짝이
`false` 이거나 position 이 없으면 회귀(exit 1)다. 둘 다 true 이면
presence 만 확인하고 mm 오차는 한도가 적히기 전에는 적용하지 않는다.

stamp 와 detection_id 는 비교하지 않는다 (bag 재생마다 달라진다).

파일 두 개: 없는 경로는 입력 계약 위반(exit 2)이다. 오타를 회귀로 읽으면
채집 당일에 모델을 의심하게 된다. 디렉터리 두 개: 골든을 기준으로 순회하며
없는 짝은 회귀(exit 1)다. `detections: []` 와는 다른 사건이다.

exit: 0 통과, 1 회귀, 2 입력 계약 위반. 스키마 오류·detection_id 중복·공백·
빈 골든 디렉터리·골든 프레임에 검출이 하나도 없음은 그 프레임을 건너뛰지
않고 2 다. 파일 두 개의 `detections: []` 는 한 프레임의 주장이고 0 이다.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

IOU_MIN = 0.95
CONF_MAX_DELTA = 0.02

EXIT_PASS = 0
EXIT_REGRESSION = 1
EXIT_CONTRACT = 2

FRAME_KEYS = frozenset(
    {"frame_id", "stamp", "image_size", "source_model", "model_version", "detections"}
)
STAMP_KEYS = frozenset({"sec", "nanosec"})
IMAGE_SIZE_KEYS = frozenset({"width", "height"})
DETECTION_KEYS = frozenset(
    {
        "detection_id",
        "label",
        "confidence",
        "x",
        "y",
        "width",
        "height",
        "has_position",
        "position",
    }
)
POSITION_KEYS = frozenset({"x", "y", "z"})


class ContractError(ValueError):
    """JSON 이 README §2 스키마를 벗어났다."""


@dataclass(frozen=True, slots=True)
class Detection:
    detection_id: str
    label: str
    confidence: float
    x: float
    y: float
    width: float
    height: float
    has_position: bool
    position: tuple[float, float, float] | None


@dataclass(frozen=True, slots=True)
class Frame:
    frame_id: str
    detections: tuple[Detection, ...]
    source: str


def _unexpected_keys(data: Mapping[str, Any], allowed: frozenset[str], where: str) -> None:
    extra = sorted(set(data) - allowed)
    if extra:
        raise ContractError(f"{where}: 스키마에 없는 키 {extra}")


def _finite_float(value: object, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ContractError(f"{where}: 유한한 숫자여야 합니다 ({value!r})")
    number = float(value)
    if not math.isfinite(number):
        raise ContractError(f"{where}: 유한한 숫자여야 합니다 ({value!r})")
    return number


def _bool(value: object, where: str) -> bool:
    if not isinstance(value, bool):
        raise ContractError(f"{where}: bool 이어야 합니다 ({value!r})")
    return value


def _nonempty_str(value: object, where: str, *, max_length: int | None = None) -> str:
    if not isinstance(value, str):
        raise ContractError(f"{where}: 문자열이어야 합니다 ({value!r})")
    if value.strip() == "":
        raise ContractError(f"{where}: 빈 값·공백만 있는 값은 금지입니다")
    if max_length is not None and len(value) > max_length:
        raise ContractError(f"{where}: 길이 {len(value)} > {max_length}")
    return value


def box_iou(left: Detection, right: Detection) -> float:
    """정규화 top-left bbox (x, y, width, height) 의 축정렬 IoU."""
    ax2 = left.x + left.width
    ay2 = left.y + left.height
    bx2 = right.x + right.width
    by2 = right.y + right.height
    overlap_w = max(0.0, min(ax2, bx2) - max(left.x, right.x))
    overlap_h = max(0.0, min(ay2, by2) - max(left.y, right.y))
    intersection = overlap_w * overlap_h
    union = left.width * left.height + right.width * right.height - intersection
    if union <= 0.0:
        return 0.0
    return intersection / union


def _parse_position(raw: object, where: str) -> tuple[float, float, float]:
    if not isinstance(raw, dict):
        raise ContractError(f"{where}: position 은 {{x, y, z}} 객체여야 합니다")
    _unexpected_keys(raw, POSITION_KEYS, where)
    missing = POSITION_KEYS - set(raw)
    if missing:
        raise ContractError(f"{where}: position 에 {sorted(missing)} 가 없습니다")
    return (
        _finite_float(raw["x"], f"{where}.x"),
        _finite_float(raw["y"], f"{where}.y"),
        _finite_float(raw["z"], f"{where}.z"),
    )


def _parse_detection(raw: object, where: str) -> Detection:
    if not isinstance(raw, dict):
        raise ContractError(f"{where}: 객체여야 합니다")
    _unexpected_keys(raw, DETECTION_KEYS, where)
    for key in DETECTION_KEYS - {"position"}:
        if key not in raw:
            raise ContractError(f"{where}: '{key}' 가 없습니다")
    detection_id = _nonempty_str(raw["detection_id"], f"{where}.detection_id", max_length=128)
    label = _nonempty_str(raw["label"], f"{where}.label", max_length=128)
    confidence = _finite_float(raw["confidence"], f"{where}.confidence")
    if not 0.0 <= confidence <= 1.0:
        raise ContractError(f"{where}.confidence: [0, 1] 밖입니다 ({confidence})")
    x = _finite_float(raw["x"], f"{where}.x")
    y = _finite_float(raw["y"], f"{where}.y")
    width = _finite_float(raw["width"], f"{where}.width")
    height = _finite_float(raw["height"], f"{where}.height")
    for name, value in (("x", x), ("y", y), ("width", width), ("height", height)):
        if not 0.0 <= value <= 1.0:
            raise ContractError(f"{where}.{name}: [0, 1] 밖입니다 ({value})")
    if width <= 0.0 or height <= 0.0:
        raise ContractError(f"{where}: width/height 는 0 보다 커야 합니다")
    has_position = _bool(raw["has_position"], f"{where}.has_position")
    position: tuple[float, float, float] | None = None
    if has_position:
        if "position" not in raw:
            raise ContractError(f"{where}: has_position=true 인데 position 이 없습니다")
        position = _parse_position(raw["position"], f"{where}.position")
    elif "position" in raw:
        # 비교 대상은 아니지만, 있으면 형태만이라도 스키마를 지킨다.
        position = _parse_position(raw["position"], f"{where}.position")
    return Detection(
        detection_id=detection_id,
        label=label,
        confidence=confidence,
        x=x,
        y=y,
        width=width,
        height=height,
        has_position=has_position,
        position=position,
    )


def parse_frame(raw: object, source: str) -> Frame:
    if not isinstance(raw, dict):
        raise ContractError(f"{source}: 최상위는 객체여야 합니다")
    _unexpected_keys(raw, FRAME_KEYS, source)
    for key in FRAME_KEYS:
        if key not in raw:
            raise ContractError(f"{source}: '{key}' 가 없습니다")
    frame_id = _nonempty_str(raw["frame_id"], f"{source}.frame_id")
    _nonempty_str(raw["source_model"], f"{source}.source_model", max_length=128)
    _nonempty_str(raw["model_version"], f"{source}.model_version", max_length=128)
    stamp = raw["stamp"]
    if not isinstance(stamp, dict):
        raise ContractError(f"{source}.stamp: 객체여야 합니다")
    _unexpected_keys(stamp, STAMP_KEYS, f"{source}.stamp")
    if set(stamp) != STAMP_KEYS:
        raise ContractError(f"{source}.stamp: sec/nanosec 이 필요합니다")
    if not isinstance(stamp["sec"], int) or isinstance(stamp["sec"], bool) or stamp["sec"] < 0:
        raise ContractError(f"{source}.stamp.sec: 0 이상 정수여야 합니다")
    nanosec = stamp["nanosec"]
    if not isinstance(nanosec, int) or isinstance(nanosec, bool) or not 0 <= nanosec <= 999_999_999:
        raise ContractError(f"{source}.stamp.nanosec: 0..999999999 정수여야 합니다")
    image_size = raw["image_size"]
    if not isinstance(image_size, dict):
        raise ContractError(f"{source}.image_size: 객체여야 합니다")
    _unexpected_keys(image_size, IMAGE_SIZE_KEYS, f"{source}.image_size")
    if set(image_size) != IMAGE_SIZE_KEYS:
        raise ContractError(f"{source}.image_size: width/height 가 필요합니다")
    for name in ("width", "height"):
        value = image_size[name]
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            raise ContractError(f"{source}.image_size.{name}: 양의 정수여야 합니다")
    detections_raw = raw["detections"]
    if not isinstance(detections_raw, list):
        raise ContractError(f"{source}.detections: 배열이어야 합니다")
    detections = tuple(
        _parse_detection(item, f"{source}.detections[{index}]")
        for index, item in enumerate(detections_raw)
    )
    ids = [item.detection_id for item in detections]
    if len(ids) != len(set(ids)):
        seen: set[str] = set()
        dupes = []
        for item_id in ids:
            if item_id in seen:
                dupes.append(item_id)
            seen.add(item_id)
        raise ContractError(f"{source}: detection_id 가 중복입니다 {dupes}")
    return Frame(frame_id=frame_id, detections=detections, source=source)


def load_frame(path: Path) -> Frame:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ContractError(f"{path}: 읽을 수 없습니다 ({exc})") from exc
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ContractError(f"{path}: JSON 이 아닙니다 ({exc.msg} line {exc.lineno})") from exc
    return parse_frame(raw, str(path))


def _greedy_match(
    goldens: Sequence[Detection], actuals: Sequence[Detection]
) -> list[tuple[Detection | None, Detection | None, float]]:
    pairs: list[tuple[float, int, int]] = []
    for i, golden in enumerate(goldens):
        for j, actual in enumerate(actuals):
            pairs.append((box_iou(golden, actual), i, j))
    pairs.sort(key=lambda item: (-item[0], item[1], item[2]))
    used_g: set[int] = set()
    used_a: set[int] = set()
    matched: list[tuple[Detection | None, Detection | None, float]] = []
    for score, i, j in pairs:
        if i in used_g or j in used_a:
            continue
        used_g.add(i)
        used_a.add(j)
        matched.append((goldens[i], actuals[j], score))
    for i, golden in enumerate(goldens):
        if i not in used_g:
            matched.append((golden, None, 0.0))
    for j, actual in enumerate(actuals):
        if j not in used_a:
            matched.append((None, actual, 0.0))
    return matched


def compare_frames(golden: Frame, actual: Frame) -> list[str]:
    """회귀 메시지. 비어 있으면 통과. 계약 위반은 올리지 않는다 (먼저 load)."""
    issues: list[str] = []
    frame = golden.frame_id
    golden_labels = {item.label for item in golden.detections}
    actual_labels = {item.label for item in actual.detections}
    if golden_labels != actual_labels:
        missing = sorted(golden_labels - actual_labels)
        extra = sorted(actual_labels - golden_labels)
        if missing:
            issues.append(f"frame {frame}: 라벨 누락 {missing}")
        if extra:
            issues.append(f"frame {frame}: 라벨 추가 {extra}")
        return issues

    by_label_g: dict[str, list[Detection]] = {}
    by_label_a: dict[str, list[Detection]] = {}
    for item in golden.detections:
        by_label_g.setdefault(item.label, []).append(item)
    for item in actual.detections:
        by_label_a.setdefault(item.label, []).append(item)

    for label in sorted(golden_labels):
        for left, right, iou in _greedy_match(by_label_g[label], by_label_a[label]):
            if left is None:
                issues.append(
                    f"frame {frame}: 라벨 '{label}' 실측에만 있는 박스 "
                    f"detection_id={right.detection_id}"
                )
                continue
            if right is None:
                issues.append(
                    f"frame {frame}: 라벨 '{label}' 골든 박스 "
                    f"detection_id={left.detection_id} 에 짝이 없습니다"
                )
                continue
            if iou < IOU_MIN:
                issues.append(
                    f"frame {frame}: 라벨 '{label}' IoU={iou:.4f} < {IOU_MIN:g} "
                    f"(golden {left.detection_id} ↔ actual {right.detection_id})"
                )
            delta = abs(left.confidence - right.confidence)
            if delta > CONF_MAX_DELTA:
                issues.append(
                    f"frame {frame}: 라벨 '{label}' |Δconfidence|={delta:.4f} "
                    f"> {CONF_MAX_DELTA:g} "
                    f"({left.confidence:.4f} vs {right.confidence:.4f}; "
                    f"golden {left.detection_id} ↔ actual {right.detection_id})"
                )
            if left.has_position:
                if not right.has_position or right.position is None:
                    issues.append(
                        f"frame {frame}: 라벨 '{label}' 골든 has_position=true 인데 "
                        f"짝은 false (golden {left.detection_id} ↔ actual "
                        f"{right.detection_id})"
                    )
    return issues


def compare_files(golden_path: Path, actual_path: Path) -> tuple[int, list[str]]:
    if not golden_path.is_file():
        return EXIT_CONTRACT, [f"{golden_path}: 읽을 수 없습니다"]
    if not actual_path.is_file():
        return EXIT_CONTRACT, [
            f"{actual_path}: 프레임 파일이 없습니다. "
            "detections 가 [] 인 골든(모델이 이 프레임에서 아무것도 못 봄)과 "
            "다른 사건입니다 — 메시지가 없어서 비교할 실측이 없습니다. "
            "파일 단위에서 없는 경로는 입력 계약 위반입니다."
        ]
    try:
        golden = load_frame(golden_path)
        actual = load_frame(actual_path)
    except ContractError as exc:
        return EXIT_CONTRACT, [str(exc)]
    issues = compare_frames(golden, actual)
    if issues:
        return EXIT_REGRESSION, issues
    return EXIT_PASS, [f"pass: frame {golden.frame_id} ({len(golden.detections)} detections)"]


def json_filenames(directory: Path) -> list[str]:
    return sorted(
        path.name for path in directory.iterdir() if path.is_file() and path.suffix == ".json"
    )


def compare_directories(golden_dir: Path, actual_dir: Path) -> tuple[int, list[str]]:
    """Walk the golden directory. Walking actual hides missing frames."""
    if not golden_dir.is_dir():
        return EXIT_CONTRACT, [f"{golden_dir}: 디렉터리가 아닙니다"]
    if not actual_dir.is_dir():
        return EXIT_CONTRACT, [f"{actual_dir}: 디렉터리가 아닙니다"]

    golden_names = json_filenames(golden_dir)
    actual_names = set(json_filenames(actual_dir))
    if not golden_names:
        return EXIT_CONTRACT, [f"{golden_dir}: 골든 JSON 이 없습니다"]

    parsed_goldens: list[Frame] = []
    for name in golden_names:
        try:
            parsed_goldens.append(load_frame(golden_dir / name))
        except ContractError as exc:
            return EXIT_CONTRACT, [str(exc)]
    # Collection-level require_detections. A single empty frame is a real
    # claim; a directory whose frames are all empty is a vacuous golden set.
    if not any(frame.detections for frame in parsed_goldens):
        return EXIT_CONTRACT, [
            f"{golden_dir}: 골든 프레임에 검출이 하나도 없습니다. "
            "빈 골든은 회귀 검사를 영구히 무력화합니다 "
            "(dump_golden.require_detections 와 같은 이유)."
        ]

    lines: list[str] = []
    passed = 0
    regressions = 0
    missing = 0
    # Golden-side walk is the gate invariant. Do not iterate actual_names here.
    for name in golden_names:
        actual_path = actual_dir / name
        if not actual_path.is_file():
            missing += 1
            regressions += 1
            lines.append(
                f"{name}: 프레임 파일이 없습니다. "
                "detections 가 [] 인 골든(모델이 이 프레임에서 아무것도 못 봄)과 "
                "다른 사건입니다 — 메시지가 없어서 비교할 실측이 없습니다."
            )
            continue
        code, frame_lines = compare_files(golden_dir / name, actual_path)
        if code == EXIT_CONTRACT:
            prefixed = [f"{name}: {line}" for line in frame_lines]
            return EXIT_CONTRACT, prefixed
        if code == EXIT_REGRESSION:
            regressions += 1
            lines.extend(frame_lines)
        else:
            passed += 1

    extra_names = sorted(actual_names - set(golden_names))
    for name in extra_names:
        lines.append(f"{name}: 실측에만 있는 프레임 (골든 기준 순회라 비교하지 않음)")

    compared = len(golden_names)
    summary = f"요약: 비교 {compared} 통과 {passed} 회귀 {regressions} 누락 {missing}"
    if extra_names:
        summary += f" 실측만 {len(extra_names)}"
    lines.append(summary)
    if regressions:
        return EXIT_REGRESSION, lines
    return EXIT_PASS, lines


def compare_paths(golden: Path, actual: Path) -> tuple[int, list[str]]:
    golden_is_dir = golden.is_dir()
    actual_is_dir = actual.is_dir()
    if golden_is_dir or actual_is_dir:
        if not (golden_is_dir and actual_is_dir):
            return EXIT_CONTRACT, [
                f"둘 다 디렉터리이거나 둘 다 파일이어야 합니다 (golden={golden} actual={actual})"
            ]
        return compare_directories(golden, actual)
    return compare_files(golden, actual)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("golden", type=Path, help="골든 프레임 JSON 또는 디렉터리")
    parser.add_argument("actual", type=Path, help="실측 프레임 JSON 또는 디렉터리")
    args = parser.parse_args(argv)
    code, lines = compare_paths(args.golden, args.actual)
    stream = sys.stdout if code == EXIT_PASS else sys.stderr
    for line in lines:
        print(line, file=stream)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
