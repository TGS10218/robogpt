#!/usr/bin/env python3
"""bag 재생 + 검출 수집 오케스트레이션.

사람이 하던 순서(QoS 오버라이드 → `ros2 bag play` → `/rokey/detections`
수집 → §2 JSON)를 한 명령으로 묶는다. 판정(IoU / Δconf)은 비교기가 소유하고
이 스크립트는 열지 않는다.

재생 명령은 항상 `--qos-profile-overrides-path` 를 붙인다. 오버라이드 없이
도는 경로는 없다. 발행·구독 reliability 가 어긋나면 에러 없이 0건이 흐르고
(Phase 1.5 빈 bag 세 번) 그게 가장 찾기 어려운 실패다.

오버라이드가 이미지 토픽을 BEST_EFFORT 로 발행하게 만든다. 실기 D435i 는
RELIABLE 로 발행한다 (2026-09-03 20:18 실측). 정본 값과 그 근거, 그리고 재생을
실기에 맞출지는 `config/bag_qos_override.yaml` 주석과
`docs/planning/project-brief.md` 「bag 재생 reliability」에 있다.

`ROS_DOMAIN_ID` 는 시작 시 출력한다. 교육장 레거시는 60, 우리 기본은 .env.
조용히 다른 도메인의 토픽을 잡거나 못 잡는 게 가장 찾기 어려운 실패다.

detection_node 는 이 하네스가 띄우지 않는다. `/rokey/detections` 를 이미
발행 중인 같은 도메인에서 실행한다.

stamp 는 DetectionArray 헤더(노드가 컬러 이미지 header 를 복사한 값)를
그대로 쓴다. 추론 시각·재생 시각으로 덮어쓰지 않는다.

`--skip N` 은 앞쪽 N개 DetectionArray 를 버린다. BEST_EFFORT + VOLATILE 구독은
rosbag2_player 가 detection_node 를 발견하기 전 프레임을 잃고, 그 창이 실행마다
다르다. bag 맨 앞 프레임을 골든으로 쓰면 다음 실행에서 그 stamp 가 없어 거짓
회귀가 난다. skip 은 max-frames 상한에 포함되지 않는다.

**용도는 골든 채집 전용이다.** 회귀 재생(actual dump)에는 쓰지 않는다. skip 은
수신 프레임 개수 기준이라 bag 프레임과 정렬되지 않고, 골든·회귀 양쪽에 같이
걸면 효과가 상쇄돼 거짓 회귀(`프레임 파일이 없습니다`)가 다시 생긴다.

`--expect-model-version` 은 쓰기 전에 모든 프레임의 `model_version` 을 대조한다.
컨테이너에 MANIFEST 가 없어 호스트에서 넘긴다. 볼륨이 구 가중치인데 저장소가
신을 주장하는 지금 상태에서, 기대와 다른 골든을 쓰지 않기 위해서다.

bag 은 저장소에 없고(`.gitignore`) 마스터 PC `~/rokey_bags/` 에 있다. 신원은
`tests/fixtures/README.md` 「수집한 bag」 표가 sha256 으로 들고 있다. 이
스크립트의 재생 경로는 아직 실제 bag 으로 돌린 적이 없다 — 판정 ① 채집이
첫 실행이다.
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

COLOR_IMAGE_TOPIC = "/camera/camera/color/image_raw"
ALIGNED_DEPTH_TOPIC = "/camera/camera/aligned_depth_to_color/image_raw"
COLOR_INFO_TOPIC = "/camera/camera/color/camera_info"
ALIGNED_INFO_TOPIC = "/camera/camera/aligned_depth_to_color/camera_info"
DETECTIONS_TOPIC = "/rokey/detections"

IMAGE_TOPICS = (COLOR_IMAGE_TOPIC, ALIGNED_DEPTH_TOPIC)
COUNT_TOPICS = (
    COLOR_IMAGE_TOPIC,
    ALIGNED_DEPTH_TOPIC,
    COLOR_INFO_TOPIC,
    ALIGNED_INFO_TOPIC,
    DETECTIONS_TOPIC,
)

# ros2 bag play/record 오버라이드. 이미지에만 best_effort 를 건다.
# 런북 §B 와 같은 키.
#
# camera_info 는 오버라이드하지 않는다. A1 bag `metadata.yaml` 실측으로
# **reliable / volatile / keep_last 10** 을 offer 한다(두 토픽 각 589건).
# 전에 이 주석은 TRANSIENT_LOCAL 이라고 적고 있었고, 그 오해가 아래
# 구독자 프로파일로 옮겨 가 M4·M4' 요약의 camera_info 0건을 만들었다.
QOS_OVERRIDE: dict[str, dict[str, str | int]] = {
    COLOR_IMAGE_TOPIC: {
        "history": "keep_last",
        "depth": 10,
        "reliability": "best_effort",
        "durability": "volatile",
    },
    ALIGNED_DEPTH_TOPIC: {
        "history": "keep_last",
        "depth": 10,
        "reliability": "best_effort",
        "durability": "volatile",
    },
}


# 하네스가 camera_info 를 **구독**할 때 쓰는 프로파일. 위 오버라이드(발행 쪽)와
# 다른 것이다.
#
# `durability` 가 VOLATILE 인 것이 이 상수의 요점이다. DDS 요청/제공 규칙은
# "같아야 한다" 가 아니라 **"구독자가 더 엄하면 안 된다"** 인데, 발행자를
# 흉내 내려고 TRANSIENT_LOCAL 로 요청했다가 VOLATILE offer 와 매칭되지 않아
# 조용히 0건이 됐다. 에러도 경고도 없고 카운터만 0이라 "안 왔다" 로 읽힌다.
#
# `reliability` 는 RELIABLE 로 둔다 — offer 가 reliable 이라 호환이고, 세는
# 쪽이라 흘리지 않는 편이 낫다.
INFO_SUBSCRIPTION_QOS: dict[str, str | int] = {
    "history": "keep_last",
    "depth": 1,
    "reliability": "reliable",
    "durability": "volatile",
}


def qos_override_mapping() -> dict[str, dict[str, str | int]]:
    return {topic: dict(fields) for topic, fields in QOS_OVERRIDE.items()}


def qos_override_yaml() -> str:
    """이미지 토픽만 best_effort. camera_info 는 넣지 않는다."""
    lines: list[str] = []
    for topic, fields in QOS_OVERRIDE.items():
        lines.append(f"{topic}:")
        for key, value in fields.items():
            lines.append(f"  {key}: {value}")
    return "\n".join(lines) + "\n"


def write_qos_override(path: Path) -> Path:
    path.write_text(qos_override_yaml(), encoding="utf-8")
    return path


def play_command(bag: Path, qos_path: Path) -> list[str]:
    """오버라이드 경로는 필수 인자. 없이 재생하는 시그니처를 두지 않는다."""
    return [
        "ros2",
        "bag",
        "play",
        str(bag),
        "--qos-profile-overrides-path",
        str(qos_path),
        "--disable-keyboard-controls",
    ]


def resolve_domain_id(cli_value: int | None, environ: Mapping[str, str]) -> tuple[str, str]:
    if cli_value is not None:
        return str(cli_value), "CLI --ros-domain-id"
    raw = environ.get("ROS_DOMAIN_ID")
    if raw is not None and str(raw).strip() != "":
        return str(raw).strip(), "환경 변수"
    return "0", "환경 변수 없음 — ROS 기본값 0"


def format_topic_counts(counts: Mapping[str, int]) -> str:
    lines = ["토픽 수신 요약"]
    for topic in COUNT_TOPICS:
        lines.append(f"  {topic}: {counts.get(topic, 0)}")
    return "\n".join(lines)


class CollectionState:
    """ROS 메시지 객체 없이 카운트·컬러 크기·레코드만 쌓는다 (CI 에서 테스트)."""

    def __init__(self, *, skip: int = 0) -> None:
        self.counts: dict[str, int] = dict.fromkeys(COUNT_TOPICS, 0)
        self.size_by_stamp: dict[tuple[int, int], tuple[int, int]] = {}
        self.last_color_size: tuple[int, int] | None = None
        self.records: list[dict[str, Any]] = []
        self.skip = skip
        self.skipped_by_skip: int = 0

    def note_topic(self, topic: str) -> None:
        self.counts[topic] = self.counts.get(topic, 0) + 1

    def note_color(self, sec: int, nanosec: int, width: int, height: int) -> None:
        self.note_topic(COLOR_IMAGE_TOPIC)
        size = (width, height)
        self.size_by_stamp[(sec, nanosec)] = size
        self.last_color_size = size

    def note_detections(self, record: dict[str, Any], sec: int, nanosec: int) -> None:
        self.note_topic(DETECTIONS_TOPIC)
        if self.skipped_by_skip < self.skip:
            self.skipped_by_skip += 1
            return
        size = self.size_by_stamp.get((sec, nanosec), self.last_color_size)
        if size is not None:
            record["image_size"] = {"width": size[0], "height": size[1]}
        self.records.append(record)


def _load_dump_golden() -> ModuleType:
    path = Path(__file__).resolve().parent / "dump_golden.py"
    spec = importlib.util.spec_from_file_location("rokey_dump_golden", path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"dump_golden.py 를 불러올 수 없습니다: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _detection_fields(message: Any) -> dict[str, Any]:
    item: dict[str, Any] = {
        "detection_id": message.detection_id,
        "label": message.label,
        "confidence": float(message.confidence),
        "x": float(message.x),
        "y": float(message.y),
        "width": float(message.width),
        "height": float(message.height),
        "has_position": bool(message.has_position),
    }
    if message.has_position:
        item["position"] = {
            "x": float(message.position.x),
            "y": float(message.position.y),
            "z": float(message.position.z),
        }
    return item


def run_replay(
    *,
    bag: Path,
    out_dir: Path,
    domain_id: str,
    domain_source: str,
    detections_topic: str,
    max_frames: int,
    skip: int = 0,
    expect_model_version: str | None = None,
    drain_sec: float,
) -> int:
    """rclpy 는 여기서만 import 한다. CI 에는 없다."""
    print(f"ROS_DOMAIN_ID={domain_id} ({domain_source})")
    print(
        "detection_node 는 하네스가 띄우지 않습니다. "
        f"{detections_topic} 를 이미 발행 중이어야 합니다."
    )
    os.environ["ROS_DOMAIN_ID"] = domain_id
    if not bag.exists():
        print(
            f"bag 이 없습니다: {bag}\n"
            "bag 은 저장소에 없습니다(.gitignore). 마스터 PC 의 ~/rokey_bags/ 를 "
            "보십시오 — 신원은 tests/fixtures/README.md 「수집한 bag」 표에 있습니다.",
            file=sys.stderr,
        )
        return 2
    try:
        import rclpy
        from rclpy.node import Node
        from rclpy.qos import (
            QoSDurabilityPolicy,
            QoSHistoryPolicy,
            QoSProfile,
            QoSReliabilityPolicy,
        )
        from rokey_p2_interfaces.msg import DetectionArray
        from sensor_msgs.msg import CameraInfo, Image
    except ImportError as exc:
        print(
            "rclpy / 메시지 패키지가 없습니다. ROS 2 Jazzy 환경에서 실행하세요. "
            "이 재생 경로는 CI 와 이 PR 에서 실제 bag 으로 돌리지 않았습니다.",
            file=sys.stderr,
        )
        print(f"({exc})", file=sys.stderr)
        return 2

    dump = _load_dump_golden()

    out_dir.mkdir(parents=True, exist_ok=True)
    qos_path = Path(tempfile.mkdtemp(prefix="rokey-replay-")) / "qos_override.yaml"
    write_qos_override(qos_path)
    command = play_command(bag, qos_path)
    print(f"QoS 오버라이드: {qos_path}")
    print("재생 명령:", " ".join(command))

    state = CollectionState(skip=skip)
    image_qos = QoSProfile(
        reliability=QoSReliabilityPolicy.BEST_EFFORT,
        history=QoSHistoryPolicy.KEEP_LAST,
        depth=10,
        durability=QoSDurabilityPolicy.VOLATILE,
    )
    # INFO_SUBSCRIPTION_QOS 가 SSOT — 두 곳이 갈라지면 다시 0건이 된다.
    info_qos = QoSProfile(
        reliability=QoSReliabilityPolicy.RELIABLE,
        history=QoSHistoryPolicy.KEEP_LAST,
        depth=int(INFO_SUBSCRIPTION_QOS["depth"]),
        durability=(
            QoSDurabilityPolicy.VOLATILE
            if INFO_SUBSCRIPTION_QOS["durability"] == "volatile"
            else QoSDurabilityPolicy.TRANSIENT_LOCAL
        ),
    )

    rclpy.init()
    node = Node("replay_bag_collector")

    def on_color(msg: Any) -> None:
        state.note_color(
            int(msg.header.stamp.sec),
            int(msg.header.stamp.nanosec),
            int(msg.width),
            int(msg.height),
        )

    def on_depth(_msg: Any) -> None:
        state.note_topic(ALIGNED_DEPTH_TOPIC)

    def on_color_info(_msg: Any) -> None:
        state.note_topic(COLOR_INFO_TOPIC)

    def on_depth_info(_msg: Any) -> None:
        state.note_topic(ALIGNED_INFO_TOPIC)

    def on_detections(msg: Any) -> None:
        sec = int(msg.header.stamp.sec)
        nanosec = int(msg.header.stamp.nanosec)
        record: dict[str, Any] = {
            "stamp": {"sec": sec, "nanosec": nanosec},
            "source_model": str(msg.source_model),
            "model_version": str(msg.model_version),
            "detections": [_detection_fields(item) for item in msg.detections],
        }
        state.note_detections(record, sec, nanosec)

    node.create_subscription(Image, COLOR_IMAGE_TOPIC, on_color, image_qos)
    node.create_subscription(Image, ALIGNED_DEPTH_TOPIC, on_depth, image_qos)
    node.create_subscription(CameraInfo, COLOR_INFO_TOPIC, on_color_info, info_qos)
    node.create_subscription(CameraInfo, ALIGNED_INFO_TOPIC, on_depth_info, info_qos)
    node.create_subscription(DetectionArray, detections_topic, on_detections, image_qos)

    env = os.environ.copy()
    env["ROS_DOMAIN_ID"] = domain_id
    process = subprocess.Popen(command, env=env)
    try:
        while process.poll() is None:
            rclpy.spin_once(node, timeout_sec=0.1)
            if max_frames > 0 and len(state.records) >= max_frames:
                process.terminate()
                break
        deadline = time.monotonic() + drain_sec
        while time.monotonic() < deadline:
            rclpy.spin_once(node, timeout_sec=0.1)
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
        node.destroy_node()
        rclpy.shutdown()

    print(format_topic_counts(state.counts))
    if skip > 0:
        print(f"--skip {skip}: 앞 {state.skipped_by_skip}개 DetectionArray 버림")
    if skip > 0 and len(state.records) == 0:
        print(
            f"skip 이 너무 큽니다: --skip {skip} 인데 수신한 DetectionArray 는 "
            f"{state.skipped_by_skip + len(state.records)}개뿐입니다. "
            "골든이 0개가 됩니다.",
            file=sys.stderr,
        )
        return 1
    count = dump.collected_detection_count(state.records)
    print(f"수집된 검출 객체: {count}건 (DetectionArray {len(state.records)}개)")
    try:
        dump.require_detections(count)
        written, schema_skipped = dump.write_golden_dir(
            state.records, out_dir, expect_model_version=expect_model_version
        )
    except SystemExit as exc:
        message = exc.args[0] if exc.args else str(exc)
        if message:
            print(message, file=sys.stderr)
        return 1
    parts = [f"골든 {len(written)}개 기록"]
    if state.skipped_by_skip > 0:
        parts.append(f"--skip 으로 버림 {state.skipped_by_skip}개")
    if len(schema_skipped) > 0:
        parts.append(f"스키마 위반 건너뜀 {len(schema_skipped)}개")
    print(f"{', '.join(parts)} → {out_dir}")
    for path in written:
        print(f"  {path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--bag",
        type=Path,
        required=True,
        help="rosbag 디렉터리 또는 mcap. 저장소에 없음 — 마스터 PC 경로",
    )
    parser.add_argument("--out-dir", type=Path, required=True, help="골든 JSON 출력 디렉터리")
    parser.add_argument(
        "--ros-domain-id",
        type=int,
        default=None,
        help="미지정 시 환경 변수 ROS_DOMAIN_ID, 그것도 없으면 0",
    )
    parser.add_argument(
        "--detections-topic",
        default=DETECTIONS_TOPIC,
        help="검출 토픽 (기본 /rokey/detections)",
    )
    parser.add_argument(
        "--skip",
        type=int,
        default=0,
        help="수집을 시작하기 전에 버릴 DetectionArray 개수 (기본 0). "
        "BEST_EFFORT + VOLATILE 구독은 rosbag2_player 가 detection_node 를 "
        "발견하기 전 프레임을 잃는다. 그 창이 실행마다 달라서 bag 맨 앞 "
        "프레임을 골든으로 쓰면 거짓 회귀가 난다. "
        "skip 은 max-frames 상한에 포함되지 않는다 — "
        "--skip 30 --max-frames 10 이면 앞 30개를 버리고 그다음 10개를 쓴다. "
        "skip 이 수집 가능한 전체보다 크면 골든이 0개가 되고 실패한다. "
        "골든 채집 전용이며 회귀 재생(actual dump)에는 쓰지 않는다 — "
        "양쪽에 같이 걸면 상쇄된다.",
    )
    parser.add_argument(
        "--max-frames",
        type=int,
        default=10,
        help="수집할 DetectionArray 상한 (대표 5–10장). 0 이면 bag 끝까지. "
        "실측 dump 는 0 — 골든보다 좁으면 비교기가 누락을 회귀로 읽는다.",
    )
    parser.add_argument(
        "--drain-sec",
        type=float,
        default=2.0,
        help="play 종료 후 검출 드레인 초",
    )
    parser.add_argument(
        "--expect-model-version",
        default=None,
        help="쓰기 전에 모든 프레임의 model_version 을 이 값과 대조한다. "
        "하나라도 다르면 파일을 쓰지 않고 멈춘다. 컨테이너에 MANIFEST 가 없어 "
        "호스트에서 넘긴다. 미지정 시 대조하지 않는다.",
    )
    args = parser.parse_args(argv)
    domain_id, domain_source = resolve_domain_id(args.ros_domain_id, os.environ)
    print(f"ROS_DOMAIN_ID={domain_id} ({domain_source})")
    return run_replay(
        bag=args.bag,
        out_dir=args.out_dir,
        domain_id=domain_id,
        domain_source=domain_source,
        detections_topic=args.detections_topic,
        max_frames=args.max_frames,
        skip=args.skip,
        expect_model_version=args.expect_model_version,
        drain_sec=args.drain_sec,
    )


if __name__ == "__main__":
    raise SystemExit(main())
