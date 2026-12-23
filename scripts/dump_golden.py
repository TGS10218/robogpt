#!/usr/bin/env python3
"""수집한 검출 레코드를 README §2 골든 JSON 으로 쓴다.

출력은 `python3 scripts/compare_detections.py <golden> <actual>` 이 그대로
읽는다. 이 스크립트와 비교기 사이에 변환 단계를 두지 않는다.

판정 기준(IoU 0.95, |Δconf| 0.02)은 비교기가 소유한다. 여기서 다시 정하지
않는다.

`has_position=false` 이면 `position` 키를 생략한다. `null` 을 넣으면 비교기가
계약 위반(exit 2)으로 거부한다.

`detection_id` 중복·공백인 프레임은 골든으로 쓰지 않는다. 조용히 건너뛰지
않고 이유를 출력한다.

파일명은 `stamp` 로만 짓는다. 골든과 actual 을 같은 이름으로 짝지으려면 재생
간 안정적인 키여야 하는데, 수집 순번은 구독이 언제 붙었는지에 따라 밀린다.
같은 stamp 가 두 번 나오면 덮어쓰지 않고 멈춘다.

수집된 검출이 0건이면 실패한다. 빈 골든 JSON 은 비교기를 무조건 통과시켜
회귀 검사를 무력화한다. 그건 **채집 전체가 0건**일 때의 이야기다. 프레임
하나의 `detections` 가 `[]` 인 것은 다른 사건이다 — 모델이 그 프레임에서
아무것도 못 봤다는 관측이고, 건너뛰면 나중에 그 프레임에 박스가 생겨도
비교할 골든이 없다.

`--expect-model-version` 이 주어지면 쓰기 전에 변환된 모든 프레임의
`model_version` 을 대조한다. 하나라도 다르면 파일을 쓰지 않는다. MANIFEST 를
읽지 않는다 — 채집 컨테이너에는 `scripts/` 만 마운트되고 `models/MANIFEST.md`
는 없다. 없으면 통과로 흘러가는 것이 제일 나쁘다. 값은 호스트에서 넘긴다.

이 파일의 변환은 합성 레코드로 CI 에서 검증한다. 실제 bag 재생은 아직
돌리지 않았다 — bag 이 마스터 PC 에 복사된 뒤가 첫 실행이다.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

DETECTION_ID_MAX = 128


def collected_detection_count(records: Sequence[Mapping[str, Any]]) -> int:
    """레코드에 들어 있는 검출 객체 수. DetectionArray 메시지 수가 아니다."""
    total = 0
    for record in records:
        detections = record.get("detections")
        if isinstance(detections, list):
            total += len(detections)
    return total


def require_detections(count: int) -> None:
    """0건을 성공으로 만들지 않는다. 빈 골든을 쓰지 않기 위한 게이트."""
    if count == 0:
        raise SystemExit(
            "수집된 검출이 0건입니다. 빈 골든 JSON을 쓰지 않습니다. "
            "토픽 수신 요약·QoS 오버라이드·ROS_DOMAIN_ID·detection_node 구독을 "
            "확인하세요."
        )


def invalid_detection_ids(ids: Sequence[object]) -> str | None:
    """README §2: 배열 안 유일, 빈 값·공백 금지. 걸리면 그 프레임 전체 제외."""
    strings = ["" if item is None else str(item) for item in ids]
    blank_indexes = [index for index, item in enumerate(strings) if item.strip() == ""]
    if blank_indexes:
        return f"detection_id 공백/빈 값 (index {blank_indexes})"
    too_long = [item for item in strings if len(item) > DETECTION_ID_MAX]
    if too_long:
        return f"detection_id 길이 > {DETECTION_ID_MAX}"
    seen: set[str] = set()
    dupes: list[str] = []
    for item in strings:
        if item in seen:
            if item not in dupes:
                dupes.append(item)
        else:
            seen.add(item)
    if dupes:
        return f"detection_id 중복 {dupes}"
    return None


def _frame_label(record: Mapping[str, Any], seq: int) -> str:
    stamp = record.get("stamp")
    if isinstance(stamp, dict) and "sec" in stamp:
        nanosec = stamp.get("nanosec", 0)
        try:
            nsec = int(nanosec)
        except (TypeError, ValueError):
            nsec = 0
        return f"stamp={stamp.get('sec')}.{nsec:09d} (seq={seq})"
    return f"seq={seq}"


def _as_bool(value: object) -> bool | None:
    if isinstance(value, bool):
        return value
    return None


def _as_int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _as_float(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not math.isfinite(number):
        return None
    return number


def to_golden_detection(raw: Mapping[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """한 검출 → §2 객체. has_position=false 이면 position 키를 넣지 않는다."""
    has_position = _as_bool(raw.get("has_position"))
    if has_position is None:
        return None, "has_position 이 bool 이 아닙니다"
    label = raw.get("label")
    if not isinstance(label, str) or label.strip() == "":
        return None, "label 이 비어 있습니다"
    confidence = _as_float(raw.get("confidence"))
    if confidence is None or not 0.0 <= confidence <= 1.0:
        return None, "confidence 가 [0, 1] 의 유한한 숫자가 아닙니다"
    box: dict[str, float] = {}
    for name in ("x", "y", "width", "height"):
        number = _as_float(raw.get(name))
        if number is None or not 0.0 <= number <= 1.0:
            return None, f"{name} 가 [0, 1] 의 유한한 숫자가 아닙니다"
        box[name] = number
    if box["width"] <= 0.0 or box["height"] <= 0.0:
        return None, "width/height 는 0 보다 커야 합니다"
    detection_id = raw.get("detection_id")
    if not isinstance(detection_id, str):
        return None, "detection_id 가 문자열이 아닙니다"
    body: dict[str, Any] = {
        "detection_id": detection_id,
        "label": label,
        "confidence": confidence,
        "x": box["x"],
        "y": box["y"],
        "width": box["width"],
        "height": box["height"],
        "has_position": has_position,
    }
    if has_position:
        position = raw.get("position")
        if isinstance(position, Mapping):
            coords = position
        else:
            coords = {
                "x": raw.get("position_x"),
                "y": raw.get("position_y"),
                "z": raw.get("position_z"),
            }
        parsed: dict[str, float] = {}
        for name in ("x", "y", "z"):
            number = _as_float(coords.get(name))
            if number is None:
                return None, "has_position=true 인데 position 이 없습니다"
            parsed[name] = number
        body["position"] = parsed
    return body, None


def to_golden_frame(
    record: Mapping[str, Any], *, seq: int = 0
) -> tuple[dict[str, Any] | None, str | None]:
    """수집 레코드 → §2 프레임 dict. 제외 시 (None, 이유). stamp 를 덮어쓰지 않는다."""
    label = _frame_label(record, seq)
    detections_raw = record.get("detections")
    if not isinstance(detections_raw, list):
        return None, f"프레임 {label} 건너뜀: detections 가 배열이 아닙니다"
    ids = [item.get("detection_id") if isinstance(item, Mapping) else "" for item in detections_raw]
    id_reason = invalid_detection_ids(ids)
    if id_reason:
        return None, f"프레임 {label} 건너뜀: {id_reason}"

    stamp = record.get("stamp")
    if not isinstance(stamp, Mapping):
        return None, f"프레임 {label} 건너뜀: stamp 가 없습니다 (추론 시각으로 채우지 않음)"
    sec = _as_int(stamp.get("sec"))
    nanosec = _as_int(stamp.get("nanosec"))
    if sec is None or sec < 0 or nanosec is None or not 0 <= nanosec <= 999_999_999:
        return None, f"프레임 {label} 건너뜀: stamp.sec/nanosec 이 컬러 이미지 형식이 아닙니다"

    image_size = record.get("image_size")
    if not isinstance(image_size, Mapping):
        return None, (
            f"프레임 {label} 건너뜀: image_size 없음 "
            "(원본 컬러 프레임 크기. 1280x720 을 추측으로 넣지 않음)"
        )
    width = _as_int(image_size.get("width"))
    height = _as_int(image_size.get("height"))
    if width is None or height is None or width <= 0 or height <= 0:
        return None, f"프레임 {label} 건너뜀: image_size 가 원본 컬러 프레임의 양의 정수가 아닙니다"

    source_model = record.get("source_model")
    model_version = record.get("model_version")
    if not isinstance(source_model, str) or source_model.strip() == "":
        return None, f"프레임 {label} 건너뜀: source_model 이 비어 있습니다"
    if not isinstance(model_version, str) or model_version.strip() == "":
        return None, f"프레임 {label} 건너뜀: model_version 이 비어 있습니다"

    detections: list[dict[str, Any]] = []
    for index, item in enumerate(detections_raw):
        if not isinstance(item, Mapping):
            return None, f"프레임 {label} 건너뜀: detections[{index}] 가 객체가 아닙니다"
        converted, reason = to_golden_detection(item)
        if reason is not None or converted is None:
            return None, f"프레임 {label} 건너뜀: detections[{index}] {reason}"
        detections.append(converted)

    frame_id = record.get("frame_id")
    if not isinstance(frame_id, str) or frame_id.strip() == "":
        frame_id = f"replay:{sec}.{nanosec:09d}:{seq}"

    payload: dict[str, Any] = {
        "frame_id": frame_id,
        "stamp": {"sec": sec, "nanosec": nanosec},
        "image_size": {"width": width, "height": height},
        "source_model": source_model,
        "model_version": model_version,
        "detections": detections,
    }
    return payload, None


def golden_filename(payload: Mapping[str, Any]) -> str:
    """stamp 만으로 이름을 짓는다. 수집 순번을 붙이지 않는다.

    stamp 는 bag 헤더 값이라 같은 bag 을 다시 재생해도 같다. 수집 순번은
    구독이 언제 붙었는지에 달려 있고, 이미지 토픽이 BEST_EFFORT 라 첫
    프레임 유실이 흔하다. 순번을 이름에 넣으면 한 프레임만 밀려도 골든과
    actual 의 이름이 하나도 겹치지 않아 짝을 손으로 찾아야 한다.
    """
    stamp = payload["stamp"]
    return f"replay_{stamp['sec']}_{stamp['nanosec']:09d}.json"


def duplicate_filenames(names: Sequence[str]) -> list[str]:
    """같은 stamp 로 두 번 이상 나온 파일명. 없으면 빈 목록."""
    counts: dict[str, int] = {}
    for name in names:
        counts[name] = counts.get(name, 0) + 1
    return sorted(name for name, count in counts.items() if count > 1)


def unexpected_model_versions(
    payloads: Sequence[Mapping[str, Any]], expect_model_version: str
) -> list[str]:
    """기대와 다른 model_version. 등장 순, 중복 제거. 전부 같으면 빈 목록."""
    found: list[str] = []
    seen: set[str] = set()
    for payload in payloads:
        version = str(payload["model_version"])
        if version != expect_model_version and version not in seen:
            seen.add(version)
            found.append(version)
    return found


def write_golden_dir(
    records: Sequence[Mapping[str, Any]],
    out_dir: Path,
    *,
    expect_model_version: str | None = None,
) -> tuple[list[Path], list[str]]:
    """유효한 프레임만 out_dir 에 쓴다. 0건이면 파일을 만들지 않고 실패한다.

    변환을 먼저 끝내고 파일명 충돌을 확인한 뒤에 쓴다. 계약 위반으로 멈출 때
    반쯤 쓴 골든 디렉터리를 남기지 않기 위해서다. `expect_model_version` 대조도
    같은 자리(쓰기 전)에 둔다. None 이면 대조하지 않는다.
    """
    require_detections(collected_detection_count(records))
    converted: list[tuple[str, dict[str, Any]]] = []
    skipped: list[str] = []
    for seq, record in enumerate(records):
        payload, reason = to_golden_frame(record, seq=seq)
        if reason is not None or payload is None:
            skipped.append(reason or f"seq={seq} 건너뜀")
            print(skipped[-1], file=sys.stderr)
            continue
        converted.append((golden_filename(payload), payload))

    duplicates = duplicate_filenames([name for name, _ in converted])
    if duplicates:
        raise SystemExit(
            f"같은 stamp 의 프레임이 여러 개입니다: {', '.join(duplicates)}. "
            "DetectionArray 는 컬러 프레임 하나당 하나이고 stamp 를 그 헤더에서 "
            "복사하므로 stamp 는 유일해야 합니다. 한쪽을 조용히 덮어쓰지 않고 "
            "멈춥니다 — 같은 토픽을 두 노드가 발행하고 있지 않은지 확인하세요."
        )
    if expect_model_version is not None:
        actual = unexpected_model_versions(
            [payload for _, payload in converted], expect_model_version
        )
        if actual:
            raise SystemExit(
                f"기대 model_version 은 {expect_model_version!r} 인데 "
                f"프레임이 {actual} 를 실었습니다. 파일을 쓰지 않습니다. "
                "볼륨의 /models/best.pt 를 교체하지 않았을 가능성이 있습니다 "
                "(저장소가 주장하는 가중치와 볼륨의 파일이 다를 수 있습니다)."
            )
    if not converted:
        raise SystemExit(
            "검출은 있었으나 골든으로 쓸 프레임이 0개입니다. "
            "detection_id 중복·공백 등으로 제외된 이유를 위에 출력했습니다."
        )

    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name, payload in converted:
        path = out_dir / name
        path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        written.append(path)
    return written, skipped


def load_records(path: Path) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8")
    stripped = text.lstrip()
    if stripped.startswith("["):
        data = json.loads(text)
        if not isinstance(data, list):
            raise SystemExit(f"{path}: JSON 배열이어야 합니다")
        records = []
        for index, item in enumerate(data):
            if not isinstance(item, dict):
                raise SystemExit(f"{path}: 레코드[{index}] 가 객체가 아닙니다")
            records.append(item)
        return records
    records = []
    for line_no, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError as exc:
            raise SystemExit(f"{path}:{line_no}: JSON 이 아닙니다 ({exc.msg})") from exc
        if not isinstance(item, dict):
            raise SystemExit(f"{path}:{line_no}: 레코드가 객체가 아닙니다")
        records.append(item)
    return records


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("records", type=Path, help="수집 레코드 JSONL 또는 JSON 배열")
    parser.add_argument("--out-dir", type=Path, required=True, help="골든 JSON 출력 디렉터리")
    parser.add_argument(
        "--expect-model-version",
        default=None,
        help="쓰기 전에 모든 프레임의 model_version 을 이 값과 대조한다. "
        "하나라도 다르면 파일을 쓰지 않고 멈춘다. 컨테이너에 MANIFEST 가 없어 "
        "호스트에서 넘긴다. 미지정(None) 이면 대조하지 않는다.",
    )
    args = parser.parse_args(argv)
    if not args.records.is_file():
        print(f"파일이 없습니다: {args.records}", file=sys.stderr)
        return 2
    try:
        records = load_records(args.records)
        written, skipped = write_golden_dir(
            records, args.out_dir, expect_model_version=args.expect_model_version
        )
    except SystemExit as exc:
        message = exc.args[0] if exc.args else str(exc)
        if message:
            print(message, file=sys.stderr)
        return 1
    print(f"골든 {len(written)}개 기록, 건너뜀 {len(skipped)}개 → {args.out_dir}")
    for path in written:
        print(f"  {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
